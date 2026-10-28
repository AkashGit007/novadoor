import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from backend.app.database.models import Attendance, Employee, EmployeePresence, MovementEvent, UnknownEvent
from backend.app.services.employee_service import deactivate_employee, normalise_code, upsert_employee
from backend.app.services.event_service import (
    IngestStatus, ingest_movement, ingest_unknown, rebuild_all, rebuild_day,
)
from contracts.events import Direction, MovementEventIn, UnknownEventIn

IST = ZoneInfo("Asia/Kolkata")
D = datetime(2026, 10, 15, tzinfo=IST)
AFTER = datetime(2026, 10, 16, 9, 0, tzinfo=IST)     # the day is over
DAY = D.date()


def ts(hhmm, base=D):
    h, m = map(int, hhmm.split(":"))
    return base.replace(hour=h, minute=m)


def mov(code, hhmm, typ, **kw):
    return MovementEventIn(employee_code=code, event_type=Direction(typ), occurred_at=kw.pop("at", ts(hhmm)),
                           camera_id="cam-main", track_id=kw.pop("track", 1), confidence=0.8, **kw)


def ingest(s, ev, **kw):
    return ingest_movement(s, ev, tz=IST, now=kw.pop("now", AFTER), **kw)


@pytest.fixture
def emp(session):
    e, _ = upsert_employee(session, "EMP1", "Akash", "Data")
    return e


def attendance(session, emp_id, day=DAY):
    session.expire_all()
    return session.scalar(select(Attendance).where(Attendance.employee_id == emp_id, Attendance.attendance_date == day))


SEQ = [("09:12", "IN"), ("13:04", "OUT"), ("13:47", "IN"), ("18:21", "OUT")]


def test_full_day_matches_proposal_example(session, emp):
    for hhmm, typ in SEQ:
        assert ingest(session, mov("EMP1", hhmm, typ)).status == IngestStatus.CREATED
    a = attendance(session, emp.id)
    assert a.total_time_inside_seconds == 8 * 3600 + 26 * 60
    assert a.break_seconds == 43 * 60
    assert (a.entries_count, a.exits_count) == (2, 2)
    assert a.attendance_status == "COMPLETE" and not a.needs_review
    assert session.scalar(select(func.count()).select_from(Attendance)) == 1


def test_attendance_date_uses_office_timezone(session, emp):
    late = datetime(2026, 10, 15, 20, 0, tzinfo=timezone.utc)      # 01:30 on the 16th in IST
    res = ingest(session, mov("EMP1", "00:00", "IN", at=late))
    assert res.attendance_date == datetime(2026, 10, 16).date()


def test_duplicate_event_uid_is_ignored(session, emp):
    e = mov("EMP1", "09:00", "IN")
    assert ingest(session, e).status == IngestStatus.CREATED
    assert ingest(session, e).status == IngestStatus.DUPLICATE
    assert session.scalar(select(func.count()).select_from(MovementEvent)) == 1
    assert attendance(session, emp.id).entries_count == 1


def test_duplicate_in_stored_but_flagged(session, emp):
    ingest(session, mov("EMP1", "09:00", "IN"))
    res = ingest(session, mov("EMP1", "09:05", "IN"))
    assert res.is_anomalous and res.anomaly_reason == "duplicate_in"
    ingest(session, mov("EMP1", "10:00", "OUT"))
    a = attendance(session, emp.id)
    assert a.total_time_inside_seconds == 3600 and a.needs_review and a.attendance_status == "NEEDS_REVIEW"
    assert session.scalar(select(func.count()).select_from(MovementEvent)) == 3     # nothing silently dropped


def test_out_without_in_flagged_no_time_invented(session, emp):
    res = ingest(session, mov("EMP1", "09:00", "OUT"))
    assert res.is_anomalous and res.anomaly_reason == "out_without_in"
    a = attendance(session, emp.id)
    assert a.first_entry is None and a.total_time_inside_seconds == 0 and a.needs_review


def test_unclosed_day_needs_review_but_running_day_does_not(session, emp):
    ingest(session, mov("EMP1", "09:00", "IN"), now=AFTER)
    a = attendance(session, emp.id)
    assert a.needs_review and a.review_reasons == ["open_session_at_day_end"] and a.last_exit is None
    rebuild_day(session, emp.id, DAY, tz=IST, now=ts("14:00"))
    session.commit()
    a = attendance(session, emp.id)
    assert a.attendance_status == "IN_PROGRESS" and not a.needs_review and a.total_time_inside_seconds == 5 * 3600


def test_out_of_order_arrival_equals_in_order(factory):
    results = []
    for order in (SEQ, list(reversed(SEQ))):
        s = factory()
        s.execute(text("DELETE FROM movement_events")); s.execute(text("DELETE FROM attendance"))
        s.execute(text("DELETE FROM employee_presence")); s.execute(text("DELETE FROM employees")); s.commit()
        e, _ = upsert_employee(s, "EMP1", "Akash")
        for hhmm, typ in order:
            ingest(s, mov("EMP1", hhmm, typ))
        a = attendance(s, e.id)
        results.append((a.total_time_inside_seconds, a.break_seconds, a.entries_count, a.exits_count,
                        a.needs_review, a.first_entry.replace(tzinfo=None), a.last_exit.replace(tzinfo=None)))
        pres = s.get(EmployeePresence, e.id)
        assert pres.state == "OUTSIDE"                  # decided by the latest event by time, not arrival
        s.close()
    assert results[0] == results[1]


def test_late_event_resolves_earlier_anomaly(session, emp):
    ingest(session, mov("EMP1", "10:00", "OUT"))        # arrives first: looks like OUT without IN
    assert attendance(session, emp.id).needs_review
    ingest(session, mov("EMP1", "09:00", "IN"))         # the earlier IN arrives late
    a = attendance(session, emp.id)
    assert not a.needs_review and a.total_time_inside_seconds == 3600
    flags = session.scalars(select(MovementEvent.is_anomalous)).all()
    assert not any(flags)


def test_presence_follows_latest_event(session, emp):
    ingest(session, mov("EMP1", "09:00", "IN"))
    assert session.get(EmployeePresence, emp.id).state == "INSIDE"
    ingest(session, mov("EMP1", "10:00", "OUT"))
    session.expire_all()
    p = session.get(EmployeePresence, emp.id)
    assert p.state == "OUTSIDE" and p.last_event_id is not None


def test_unregistered_code_is_kept_as_unknown_event(session):
    res = ingest(session, mov("NOBODY", "09:00", "IN"))
    assert res.status == IngestStatus.UNREGISTERED_EMPLOYEE
    u = session.scalar(select(UnknownEvent))
    assert u.reason.startswith("unregistered_employee_code:NOBODY") and u.direction == "IN"
    assert session.scalar(select(func.count()).select_from(Attendance)) == 0


def test_inactive_employee_events_not_attributed(session, emp):
    deactivate_employee(session, "EMP1")
    assert ingest(session, mov("EMP1", "09:00", "IN")).status == IngestStatus.UNREGISTERED_EMPLOYEE


def test_reingest_after_registering_employee_attributes_event(session):
    e = mov("EMP7", "09:00", "IN")
    assert ingest(session, e).status == IngestStatus.UNREGISTERED_EMPLOYEE
    upsert_employee(session, "EMP7", "Late Registered")
    assert ingest(session, e).status == IngestStatus.CREATED
    assert session.scalar(select(func.count()).select_from(UnknownEvent)) == 0     # parked copy removed


def test_unknown_person_event_idempotent(session):
    e = UnknownEventIn(occurred_at=ts("11:00"), camera_id="cam-main", direction=Direction.IN)
    assert ingest_unknown(session, e).status == IngestStatus.CREATED
    assert ingest_unknown(session, e).status == IngestStatus.DUPLICATE
    assert session.scalar(select(func.count()).select_from(UnknownEvent)) == 1


# ---- database-level guarantees -------------------------------------------------------------
def test_db_rejects_second_attendance_row_for_same_day(session, emp):
    session.add(Attendance(employee_id=emp.id, attendance_date=DAY)); session.commit()
    session.add(Attendance(employee_id=emp.id, attendance_date=DAY))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_db_rejects_bad_event_type(session, emp):
    session.add(MovementEvent(event_uid=uuid4(), employee_id=emp.id, event_type="BAD", occurred_at=ts("09:00"),
                              attendance_date=DAY, camera_id="c", track_id=1, confidence=0.5))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_db_rejects_duplicate_event_uid(session, emp):
    u = uuid4()
    for _ in range(2):
        session.add(MovementEvent(event_uid=u, employee_id=emp.id, event_type="IN", occurred_at=ts("09:00"),
                                  attendance_date=DAY, camera_id="c", track_id=1, confidence=0.5))
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_rebuild_all_repairs_corrupted_projections(session, emp):
    for hhmm, typ in SEQ:
        ingest(session, mov("EMP1", hhmm, typ))
    session.execute(text("UPDATE attendance SET total_time_inside_seconds = 1, entries_count = 99"))
    session.execute(text("UPDATE employee_presence SET state = 'INSIDE'"))
    session.commit()
    assert rebuild_all(session, tz=IST, now=AFTER) == 1
    a = attendance(session, emp.id)
    assert a.total_time_inside_seconds == 8 * 3600 + 26 * 60 and a.entries_count == 2
    session.expire_all()
    assert session.get(EmployeePresence, emp.id).state == "OUTSIDE"


def test_overnight_mode_carries_presence_into_next_day(session, emp):
    ingest(session, mov("EMP1", "22:00", "IN"), overnight=True, now=AFTER)
    day2 = D + timedelta(days=1)
    ingest(session, mov("EMP1", "06:00", "OUT", at=ts("06:00", day2)), overnight=True, now=AFTER)
    a1 = attendance(session, emp.id, DAY)
    a2 = attendance(session, emp.id, day2.date())
    assert a1.total_time_inside_seconds == 2 * 3600 and not a1.needs_review
    assert a2.total_time_inside_seconds == 6 * 3600 and not a2.needs_review


def test_employee_service_validation(session):
    with pytest.raises(ValueError):
        normalise_code("bad code!")
    e, created = upsert_employee(session, " EMP9 ", "Name")
    assert created and e.employee_code == "EMP9"
    e2, created2 = upsert_employee(session, "EMP9", "New Name")
    assert not created2 and e2.id == e.id and e2.name == "New Name"
    assert session.scalar(select(func.count()).select_from(Employee)) == 1


# ---- concurrency (the per-employee lock) ---------------------------------------------------
def test_concurrent_events_for_one_employee_stay_consistent(engine, factory):
    if engine.dialect.name != "postgresql":
        pytest.skip("needs real row locks (PostgreSQL)")
    s = factory()
    emp, _ = upsert_employee(s, "EMP1", "Akash")
    s.close()

    n_sessions = 8                                       # 8 IN/OUT pairs, fired by 16 threads at once
    events = []
    for i in range(n_sessions):
        events.append(mov("EMP1", "09:00", "IN", at=ts("09:00") + timedelta(hours=i)))
        events.append(mov("EMP1", "09:00", "OUT", at=ts("09:00") + timedelta(hours=i, minutes=30)))

    barrier, errors = threading.Barrier(len(events)), []

    def worker(ev):
        sess = factory()
        try:
            barrier.wait()
            ingest(sess, ev)
        except Exception as exc:                          # noqa: BLE001
            errors.append(exc)
        finally:
            sess.close()

    threads = [threading.Thread(target=worker, args=(e,)) for e in events]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors

    v = factory()
    assert v.scalar(select(func.count()).select_from(Attendance)) == 1
    a = attendance(v, emp.id)
    assert (a.entries_count, a.exits_count) == (n_sessions, n_sessions)
    assert a.total_time_inside_seconds == n_sessions * 1800 and not a.needs_review
    assert v.scalar(select(func.count()).select_from(MovementEvent)) == 2 * n_sessions
    v.close()


def test_concurrent_same_event_uid_inserts_once(engine, factory):
    if engine.dialect.name != "postgresql":
        pytest.skip("needs real row locks (PostgreSQL)")
    s = factory(); upsert_employee(s, "EMP1", "Akash"); s.close()
    ev = mov("EMP1", "09:00", "IN")
    barrier, out = threading.Barrier(6), []

    def worker():
        sess = factory()
        try:
            barrier.wait(); out.append(ingest(sess, ev).status)
        finally:
            sess.close()

    ts_ = [threading.Thread(target=worker) for _ in range(6)]
    [t.start() for t in ts_]; [t.join() for t in ts_]
    assert sorted(out).count(IngestStatus.CREATED) == 1 and out.count(IngestStatus.DUPLICATE) == 5
