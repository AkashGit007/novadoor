"""Endpoints for the camera worker (service key, not user login)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from contracts.events import MovementEventIn, UnknownEventIn, VisitorIn

from ..core.config import Settings
from ..database.models import Employee
from ..services.event_service import IngestResult, IngestStatus, _utc, ingest_movement, ingest_unknown
from ..services.notifier import notify_host
from ..services.visitor_service import ingest_visitor
from .deps import get_session, get_settings, require_service_key
from .schemas import IngestOut

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(require_service_key)])


def publish_movement(request: Request, session: Session, res: IngestResult, ev: MovementEventIn) -> None:
    """Tell connected dashboards about a newly stored event."""
    if res.status != IngestStatus.CREATED or res.employee_id is None:
        return
    emp = session.get(Employee, res.employee_id)
    request.app.state.broadcaster.publish({
        "type": "movement", "event_id": res.event_id, "employee_code": ev.employee_code,
        "name": emp.name if emp else ev.employee_code, "event_type": ev.event_type.value,
        "occurred_at": _utc(ev.occurred_at).isoformat(), "attendance_date": res.attendance_date.isoformat(),
        "anomalous": res.is_anomalous, "anomaly_reason": res.anomaly_reason})


@router.post("/events", response_model=IngestOut)
def receive_event(ev: MovementEventIn, request: Request, session: Session = Depends(get_session),
                  settings: Settings = Depends(get_settings)) -> IngestOut:
    """Idempotent: the same event_uid always returns 200, so the camera's outbox can safely retry."""
    res = ingest_movement(session, ev, tz=settings.tz, overnight=settings.allow_overnight)
    publish_movement(request, session, res, ev)
    return IngestOut(status=res.status.value, event_id=res.event_id)


@router.post("/unknown-events", response_model=IngestOut)
def receive_unknown(ev: UnknownEventIn, request: Request, session: Session = Depends(get_session)) -> IngestOut:
    res = ingest_unknown(session, ev)
    if res.status == IngestStatus.CREATED:
        request.app.state.broadcaster.publish({
            "type": "unknown", "occurred_at": _utc(ev.occurred_at).isoformat(), "camera_id": ev.camera_id,
            "direction": ev.direction.value if ev.direction else None})
    return IngestOut(status=res.status.value, event_id=res.event_id)


@router.post("/visitors", response_model=IngestOut)
def receive_visitor(v: VisitorIn, request: Request, session: Session = Depends(get_session),
                    settings: Settings = Depends(get_settings)) -> IngestOut:
    """A visitor the robot talked to. Idempotent on visit_uid, so the robot's outbox can safely retry."""
    res = ingest_visitor(session, v)
    if res.status == IngestStatus.CREATED:
        request.app.state.broadcaster.publish({
            "type": "visitor", "visitor_id": res.event_id, "name": v.name, "purpose": v.purpose,
            "occurred_at": _utc(v.occurred_at).isoformat()})
        notify_host(settings.host_notify_webhook_url, v.name, v.host, v.purpose)     # background, optional, never blocks the visitor
    return IngestOut(status=res.status.value, event_id=res.event_id)
