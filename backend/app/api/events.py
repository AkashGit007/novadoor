from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from contracts.events import MovementEventIn

from ..core.config import Settings
from ..database.models import Employee, MovementEvent, UnknownEvent
from ..services.event_service import IngestStatus, _utc, ingest_movement
from ..services.user_service import log_action
from .deps import AuthUser, client_ip, current_user, get_session, get_settings, office_today, require_admin
from .internal import publish_movement
from .schemas import IngestOut, ManualEventIn, MovementOut, UnknownEventOut, UnknownReviewIn

router = APIRouter(prefix="/api", tags=["events"])
MAX_FUTURE = timedelta(minutes=5)


@router.get("/events", response_model=list[MovementOut])
def list_events(date_: date | None = Query(default=None, alias="date"), code: str | None = None,
                limit: int = Query(default=200, ge=1, le=1000), session: Session = Depends(get_session),
                settings: Settings = Depends(get_settings), _: AuthUser = Depends(current_user)):
    day = date_ or office_today(settings)
    stmt = (select(MovementEvent, Employee).join(Employee, Employee.id == MovementEvent.employee_id)
            .where(MovementEvent.attendance_date == day)
            .order_by(MovementEvent.occurred_at.desc(), MovementEvent.id.desc()).limit(limit))
    if code:
        stmt = stmt.where(Employee.employee_code == code)
    return [MovementOut(id=m.id, employee_code=e.employee_code, name=e.name, event_type=m.event_type,
                        occurred_at=_utc(m.occurred_at), camera_id=m.camera_id, track_id=m.track_id,
                        confidence=m.confidence, is_anomalous=m.is_anomalous, anomaly_reason=m.anomaly_reason)
            for m, e in session.execute(stmt).all()]


@router.post("/events/manual", response_model=IngestOut, status_code=status.HTTP_201_CREATED)
def add_manual_event(body: ManualEventIn, request: Request, session: Session = Depends(get_session),
                     settings: Settings = Depends(get_settings), admin: AuthUser = Depends(require_admin)):
    """Admin correction (for example a missed OUT). Stored like any event, with camera_id 'manual', and audited."""
    if body.occurred_at.tzinfo is None or body.occurred_at.utcoffset() is None:
        raise HTTPException(422, "occurred_at must include a timezone offset")
    if body.occurred_at > datetime.now(timezone.utc) + MAX_FUTURE:
        raise HTTPException(422, "occurred_at is in the future")
    ev = MovementEventIn(employee_code=body.employee_code, event_type=body.event_type, occurred_at=body.occurred_at,
                         camera_id="manual", track_id=0, confidence=1.0)
    res = ingest_movement(session, ev, tz=settings.tz, overnight=settings.allow_overnight)
    if res.status != IngestStatus.CREATED:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Employee not found or not active")
    log_action(session, user_id=admin.id, action="manual_event", entity="movement_event", entity_id=str(res.event_id),
               ip=client_ip(request), details={"employee_code": body.employee_code, "event_type": body.event_type.value,
                                               "occurred_at": body.occurred_at.isoformat(), "note": body.note})
    publish_movement(request, session, res, ev)
    return IngestOut(status=res.status.value, event_id=res.event_id)


@router.get("/unknown-events", response_model=list[UnknownEventOut])
def list_unknown(reviewed: bool | None = None, limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0),
                 session: Session = Depends(get_session), _: AuthUser = Depends(require_admin)):
    stmt = select(UnknownEvent).order_by(UnknownEvent.occurred_at.desc(), UnknownEvent.id.desc()).limit(limit).offset(offset)
    if reviewed is not None:
        stmt = stmt.where(UnknownEvent.reviewed.is_(reviewed))
    return [UnknownEventOut(id=u.id, occurred_at=_utc(u.occurred_at), camera_id=u.camera_id, direction=u.direction,
                            confidence=u.confidence, reason=u.reason, reviewed=u.reviewed)
            for u in session.scalars(stmt)]


@router.patch("/unknown-events/{event_id}", response_model=UnknownEventOut)
def review_unknown(event_id: int, body: UnknownReviewIn, request: Request, session: Session = Depends(get_session),
                   admin: AuthUser = Depends(require_admin)):
    u = session.get(UnknownEvent, event_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown event not found")
    u.reviewed = body.reviewed
    session.commit()
    log_action(session, user_id=admin.id, action="unknown_event_review", entity="unknown_event", entity_id=str(u.id),
               ip=client_ip(request), details={"reviewed": body.reviewed})
    return UnknownEventOut(id=u.id, occurred_at=_utc(u.occurred_at), camera_id=u.camera_id, direction=u.direction,
                           confidence=u.confidence, reason=u.reason, reviewed=u.reviewed)
