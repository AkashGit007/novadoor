"""Visitors the robot spoke to at the entrance. Everyone signed in can read; marking attended needs ADMIN (like Review)."""
from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import Settings
from ..database.models import User, Visitor
from ..services.event_service import _utc, day_bounds
from ..services.user_service import log_action
from .deps import AuthUser, client_ip, current_user, get_session, get_settings, office_today, require_admin
from .schemas import VisitorAttendIn, VisitorOut, WaitingOut

router = APIRouter(prefix="/api/visitors", tags=["visitors"])


def _out(v: Visitor, attended_by: str | None) -> VisitorOut:
    return VisitorOut(id=v.id, occurred_at=_utc(v.occurred_at), name=v.name, purpose=v.purpose, purpose_kind=v.purpose_kind,
                      host=v.host, status=v.status, camera_id=v.camera_id, attended=v.attended,
                      attended_at=_utc(v.attended_at), attended_by=attended_by)


def _with_user():
    return select(Visitor, User.username).outerjoin(User, User.id == Visitor.attended_by_id)


@router.get("", response_model=list[VisitorOut])
def list_visitors(date_: date | None = Query(default=None, alias="date"), attended: bool | None = None,
                  limit: int = Query(default=200, ge=1, le=500), session: Session = Depends(get_session),
                  settings: Settings = Depends(get_settings), _: AuthUser = Depends(current_user)):
    """Visitors of one office day (default today), newest first. attended=false lists only those still waiting."""
    day = date_ or office_today(settings)
    start, end = day_bounds(day, settings.tz)
    stmt = (_with_user().where(Visitor.occurred_at >= _utc(start), Visitor.occurred_at < _utc(end))
            .order_by(Visitor.occurred_at.desc(), Visitor.id.desc()).limit(limit))
    if attended is not None:
        stmt = stmt.where(Visitor.attended.is_(attended))
    return [_out(v, who) for v, who in session.execute(stmt).all()]


@router.get("/waiting", response_model=WaitingOut)
def waiting_today(session: Session = Depends(get_session), settings: Settings = Depends(get_settings),
                  _: AuthUser = Depends(current_user)):
    """How many of today's visitors nobody has attended yet (the badge on the Visitors tab)."""
    day = office_today(settings)
    start, end = day_bounds(day, settings.tz)
    n = session.scalar(select(func.count()).select_from(Visitor)
                       .where(Visitor.occurred_at >= _utc(start), Visitor.occurred_at < _utc(end),
                              Visitor.attended.is_(False))) or 0
    return WaitingOut(date=day, waiting=n)


@router.patch("/{visitor_id}", response_model=VisitorOut)
def mark_attended(visitor_id: int, body: VisitorAttendIn, request: Request, session: Session = Depends(get_session),
                  admin: AuthUser = Depends(require_admin)):
    """Mark a visitor as attended (or undo). Repeating the same request changes nothing. Audited."""
    v = session.get(Visitor, visitor_id)
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Visitor not found")
    if v.attended != body.attended:
        v.attended = body.attended
        v.attended_at = datetime.now(timezone.utc) if body.attended else None
        v.attended_by_id = admin.id if body.attended else None
        session.commit()
        # No visitor name or words in the audit record: it is kept longer than the visitor list should be.
        log_action(session, user_id=admin.id, action="visitor_attended" if body.attended else "visitor_unattended",
                   entity="visitor", entity_id=str(v.id), ip=client_ip(request))
    row = session.execute(_with_user().where(Visitor.id == visitor_id)).one()
    return _out(row[0], row[1])
