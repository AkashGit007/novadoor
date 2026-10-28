from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import Settings
from ..database.models import Attendance, Employee, EmployeePresence, UnknownEvent
from ..services.event_service import _utc, day_bounds
from .deps import AuthUser, current_user, get_session, get_settings, office_today
from .schemas import AttendanceDayOut, AttendanceOut, PresenceOut, SummaryOut

router = APIRouter(prefix="/api", tags=["attendance"])
MAX_RANGE_DAYS = 92


def _row(a: Attendance, e: Employee) -> AttendanceOut:
    return AttendanceOut(
        attendance_date=a.attendance_date, employee_code=e.employee_code, name=e.name, department=e.department,
        first_entry=_utc(a.first_entry), last_exit=_utc(a.last_exit), status=a.attendance_status,
        entries_count=a.entries_count, exits_count=a.exits_count, total_inside_seconds=a.total_time_inside_seconds,
        break_seconds=a.break_seconds, needs_review=a.needs_review, review_reasons=list(a.review_reasons or []))


@router.get("/attendance", response_model=AttendanceDayOut)
def attendance_for_day(date_: date | None = Query(default=None, alias="date"), session: Session = Depends(get_session),
                       settings: Settings = Depends(get_settings), _: AuthUser = Depends(current_user)):
    day = date_ or office_today(settings)
    rows = session.execute(select(Attendance, Employee).join(Employee, Employee.id == Attendance.employee_id)
                           .where(Attendance.attendance_date == day).order_by(Employee.employee_code)).all()
    return AttendanceDayOut(date=day, timezone=settings.office_timezone, rows=[_row(a, e) for a, e in rows])


@router.get("/attendance/{code}", response_model=list[AttendanceOut])
def attendance_history(code: str, from_: date | None = Query(default=None, alias="from"), to: date | None = None,
                       session: Session = Depends(get_session), settings: Settings = Depends(get_settings),
                       _: AuthUser = Depends(current_user)):
    emp = session.scalar(select(Employee).where(Employee.employee_code == code))
    if emp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Employee not found")
    end = to or office_today(settings)
    start = from_ or end - timedelta(days=29)
    if start > end:
        raise HTTPException(422, "'from' must not be after 'to'")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(422, f"range too long (max {MAX_RANGE_DAYS} days)")
    rows = session.scalars(select(Attendance).where(Attendance.employee_id == emp.id,
                                                    Attendance.attendance_date.between(start, end))
                           .order_by(Attendance.attendance_date.desc())).all()
    return [_row(a, emp) for a in rows]


@router.get("/dashboard/summary", response_model=SummaryOut)
def summary(date_: date | None = Query(default=None, alias="date"), session: Session = Depends(get_session),
            settings: Settings = Depends(get_settings), _: AuthUser = Depends(current_user)):
    day = date_ or office_today(settings)
    start, end = day_bounds(day, settings.tz)
    active = session.scalar(select(func.count()).select_from(Employee).where(Employee.active.is_(True))) or 0
    rows = session.scalars(select(Attendance).join(Employee, Employee.id == Attendance.employee_id)
                           .where(Attendance.attendance_date == day, Employee.active.is_(True))).all()
    present = [a for a in rows if a.first_entry is not None]
    inside = session.scalar(select(func.count()).select_from(EmployeePresence)
                            .join(Employee, Employee.id == EmployeePresence.employee_id)
                            .where(EmployeePresence.state == "INSIDE", Employee.active.is_(True))) or 0
    unknown = session.scalar(select(func.count()).select_from(UnknownEvent)
                             .where(UnknownEvent.occurred_at >= start, UnknownEvent.occurred_at < end)) or 0
    avg = round(sum(a.total_time_inside_seconds for a in present) / len(present)) if present else 0
    return SummaryOut(date=day, timezone=settings.office_timezone, active_employees=active, present=len(present),
                      absent=max(0, active - len(present)), inside_now=inside,
                      needs_review=sum(1 for a in rows if a.needs_review), unknown_events=unknown,
                      average_inside_seconds=avg)


@router.get("/presence", response_model=list[PresenceOut])
def who_is_inside(session: Session = Depends(get_session), _: AuthUser = Depends(current_user)):
    rows = session.execute(select(EmployeePresence, Employee).join(Employee, Employee.id == EmployeePresence.employee_id)
                           .where(EmployeePresence.state == "INSIDE", Employee.active.is_(True))
                           .order_by(Employee.name)).all()
    return [PresenceOut(employee_code=e.employee_code, name=e.name, department=e.department, since=_utc(p.since))
            for p, e in rows]
