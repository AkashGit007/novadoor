"""Event ingestion: the one place that writes movement events and keeps attendance consistent.

Design (why it is safe):
  * Everything for one event happens in ONE transaction.
  * The employee's presence row is locked first (SELECT ... FOR UPDATE), so two events for the same
    employee are processed one after the other, never in parallel. No lost updates, no double counting.
  * The event insert is idempotent on event_uid, so the vision worker's outbox can retry forever.
  * Attendance is DERIVED: after inserting an event the whole employee-day is recomputed from the
    stored events with the pure rules in attendance_rules. That makes late or out-of-order events
    (outbox replay after an outage) come out exactly as if they had arrived in order.
  * UNIQUE(employee_id, attendance_date) plus INSERT ... ON CONFLICT DO NOTHING make a duplicate
    attendance row impossible, even under concurrency.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import StrEnum
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from contracts.events import MovementEventIn, UnknownEventIn

from ..database.models import Attendance, Employee, EmployeePresence, MovementEvent, UnknownEvent
from .attendance_rules import DaySummary, RawEvent, compute_day

logger = logging.getLogger(__name__)

REASON_UNKNOWN_PERSON = "unknown_person"
REASON_UNREGISTERED_CODE = "unregistered_employee_code"


class IngestStatus(StrEnum):
    CREATED = "created"
    DUPLICATE = "duplicate"                    # same event_uid seen before: nothing changed
    UNREGISTERED_EMPLOYEE = "unregistered_employee"   # code not in the database: stored as an unknown event


@dataclass(frozen=True, slots=True)
class IngestResult:
    status: IngestStatus
    event_id: int | None = None
    employee_id: int | None = None
    attendance_date: date | None = None
    is_anomalous: bool = False
    anomaly_reason: str | None = None


# ----------------------------------------------------------------------------- helpers
def _utc(dt: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes (stored as UTC); PostgreSQL returns aware ones."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _insert(session: Session):
    return pg_insert if session.get_bind().dialect.name == "postgresql" else sqlite_insert


def day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """Local midnight to next local midnight, as aware datetimes."""
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    nxt = day + timedelta(days=1)
    return start, datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz)


def office_date(moment: datetime, tz: ZoneInfo) -> date:
    return moment.astimezone(tz).date()


def _find_employee(session: Session, code: str) -> Employee | None:
    return session.scalar(
        select(Employee).where(Employee.employee_code == code.strip(),
                               Employee.active.is_(True), Employee.deleted_at.is_(None)))


def _lock_presence(session: Session, employee_id: int) -> EmployeePresence:
    """Create the presence row if missing, then lock it. This is the per-employee mutex."""
    session.execute(_insert(session)(EmployeePresence).values(employee_id=employee_id, state="UNKNOWN")
                    .on_conflict_do_nothing(index_elements=["employee_id"]))
    return session.execute(
        select(EmployeePresence).where(EmployeePresence.employee_id == employee_id).with_for_update()
    ).scalar_one()


# ----------------------------------------------------------------------------- derived data
def rebuild_day(session: Session, employee_id: int, day: date, *, tz: ZoneInfo,
                now: datetime | None = None, overnight: bool = False) -> DaySummary:
    """Recompute one employee-day from stored events, flag anomalous events, upsert the attendance row."""
    now = now or datetime.now(timezone.utc)
    start, end = day_bounds(day, tz)

    rows = session.execute(
        select(MovementEvent).where(MovementEvent.employee_id == employee_id,
                                    MovementEvent.attendance_date == day)
        .order_by(MovementEvent.occurred_at, MovementEvent.id)).scalars().all()
    raw = [RawEvent(r.id, _utc(r.occurred_at), r.event_type) for r in rows]

    carried_in = False
    if overnight:
        prev = session.execute(
            select(MovementEvent.event_type).where(MovementEvent.employee_id == employee_id,
                                                   MovementEvent.occurred_at < start)
            .order_by(MovementEvent.occurred_at.desc(), MovementEvent.id.desc()).limit(1)).scalar()
        carried_in = prev == "IN"

    summary = compute_day(raw, start, end, now, carried_in=carried_in, overnight=overnight)

    for r in rows:                                   # write anomaly flags back, only when they changed
        reason = summary.anomalies.get(r.id)
        if r.is_anomalous != (reason is not None) or r.anomaly_reason != reason:
            r.is_anomalous, r.anomaly_reason = reason is not None, reason

    session.execute(_insert(session)(Attendance).values(employee_id=employee_id, attendance_date=day)
                    .on_conflict_do_nothing(index_elements=["employee_id", "attendance_date"]))
    session.execute(
        update(Attendance).where(Attendance.employee_id == employee_id, Attendance.attendance_date == day)
        .values(first_entry=summary.first_entry, last_exit=summary.last_exit,
                attendance_status=summary.status, entries_count=summary.entries_count,
                exits_count=summary.exits_count, total_time_inside_seconds=summary.total_inside_seconds,
                break_seconds=summary.break_seconds, needs_review=summary.needs_review,
                review_reasons=summary.review_reasons, updated_at=datetime.now(timezone.utc)))
    return summary


def rebuild_presence(session: Session, employee_id: int) -> EmployeePresence:
    last = session.execute(
        select(MovementEvent).where(MovementEvent.employee_id == employee_id)
        .order_by(MovementEvent.occurred_at.desc(), MovementEvent.id.desc()).limit(1)).scalar_one_or_none()
    pres = _lock_presence(session, employee_id)
    if last is None:
        pres.state, pres.since, pres.last_event_id = "UNKNOWN", None, None
    else:
        pres.state = "INSIDE" if last.event_type == "IN" else "OUTSIDE"
        pres.since, pres.last_event_id = _utc(last.occurred_at), last.id
    return pres


# ----------------------------------------------------------------------------- ingestion
def ingest_movement(session: Session, ev: MovementEventIn, *, tz: ZoneInfo, now: datetime | None = None,
                    overnight: bool = False) -> IngestResult:
    """Store one recognised-employee event and update attendance + presence. Commits (or rolls back)."""
    try:
        employee = _find_employee(session, ev.employee_code)
        if employee is None:
            res = _store_unknown(session, ev.event_uid, ev.occurred_at, ev.camera_id, ev.event_type.value,
                                 ev.confidence, (REASON_UNREGISTERED_CODE + ":" + ev.employee_code)[:128])
            session.commit()
            logger.warning("event for unregistered employee code %r stored as unknown", ev.employee_code)
            return IngestResult(IngestStatus.UNREGISTERED_EMPLOYEE if res else IngestStatus.DUPLICATE)

        _lock_presence(session, employee.id)         # serialises everything below for this employee

        if session.scalar(select(MovementEvent.id).where(MovementEvent.event_uid == ev.event_uid)) is not None:
            session.rollback()
            return IngestResult(IngestStatus.DUPLICATE, employee_id=employee.id)

        day = office_date(ev.occurred_at, tz)
        row = MovementEvent(event_uid=ev.event_uid, employee_id=employee.id, event_type=ev.event_type.value,
                            occurred_at=ev.occurred_at.astimezone(timezone.utc), attendance_date=day,
                            camera_id=ev.camera_id, track_id=ev.track_id, confidence=ev.confidence)
        session.add(row)
        session.flush()
        # If this event was earlier parked as "unregistered employee code", it is attributed now: drop the parked copy.
        session.execute(delete(UnknownEvent).where(UnknownEvent.event_uid == ev.event_uid,
                                                   UnknownEvent.reason.like(REASON_UNREGISTERED_CODE + "%")))

        rebuild_day(session, employee.id, day, tz=tz, now=now, overnight=overnight)
        if overnight and day < office_date(now or datetime.now(timezone.utc), tz):
            rebuild_day(session, employee.id, day + timedelta(days=1), tz=tz, now=now, overnight=overnight)
        rebuild_presence(session, employee.id)

        session.commit()
        session.refresh(row)
        return IngestResult(IngestStatus.CREATED, row.id, employee.id, day, row.is_anomalous, row.anomaly_reason)
    except Exception:
        session.rollback()
        raise


def ingest_unknown(session: Session, ev: UnknownEventIn) -> IngestResult:
    """Store an unrecognised-person event (idempotent on event_uid). Commits."""
    try:
        created = _store_unknown(session, ev.event_uid, ev.occurred_at, ev.camera_id,
                                 ev.direction.value if ev.direction else None, ev.confidence, REASON_UNKNOWN_PERSON)
        session.commit()
        return IngestResult(IngestStatus.CREATED if created else IngestStatus.DUPLICATE)
    except Exception:
        session.rollback()
        raise


def _store_unknown(session: Session, uid, occurred_at: datetime, camera_id: str, direction: str | None,
                   confidence: float, reason: str) -> bool:
    """Insert an unknown event; False if event_uid already exists."""
    res = session.execute(_insert(session)(UnknownEvent).values(
        event_uid=uid, occurred_at=occurred_at.astimezone(timezone.utc), camera_id=camera_id,
        direction=direction, confidence=confidence, reason=reason)
        .on_conflict_do_nothing(index_elements=["event_uid"]).returning(UnknownEvent.id))
    # NOT res.rowcount: PostgreSQL + SQLAlchemy 2 reports -1 for this statement. RETURNING is unambiguous.
    return res.first() is not None


def rebuild_all(session: Session, *, tz: ZoneInfo, now: datetime | None = None, overnight: bool = False) -> int:
    """Recompute every employee-day and every presence row from movement_events. Returns days rebuilt."""
    pairs = session.execute(select(MovementEvent.employee_id, MovementEvent.attendance_date)
                            .distinct().order_by(MovementEvent.employee_id, MovementEvent.attendance_date)).all()
    for emp_id, day in pairs:
        _lock_presence(session, emp_id)
        rebuild_day(session, emp_id, day, tz=tz, now=now, overnight=overnight)
    for emp_id in {p[0] for p in pairs}:
        rebuild_presence(session, emp_id)
    session.commit()
    return len(pairs)


__all__ = ["IngestResult", "IngestStatus", "IntegrityError", "day_bounds", "ingest_movement", "ingest_unknown",
           "office_date", "rebuild_all", "rebuild_day", "rebuild_presence"]
