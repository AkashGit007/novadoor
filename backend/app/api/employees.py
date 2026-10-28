from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database.models import Employee, EmployeePresence
from ..services.employee_service import SAFE_CODE, upsert_employee
from ..services.event_service import _utc
from ..services.user_service import log_action
from .deps import AuthUser, client_ip, current_user, get_session, require_admin
from .schemas import EmployeeCreate, EmployeeOut, EmployeeUpdate

router = APIRouter(prefix="/api/employees", tags=["employees"])


def _out(emp: Employee, pres: EmployeePresence | None) -> EmployeeOut:
    return EmployeeOut(employee_code=emp.employee_code, name=emp.name, department=emp.department, email=emp.email,
                       active=emp.active, presence_state=pres.state if pres else "UNKNOWN",
                       presence_since=_utc(pres.since) if pres else None)


def _get(session: Session, code: str) -> tuple[Employee, EmployeePresence | None]:
    row = session.execute(select(Employee, EmployeePresence)
                          .outerjoin(EmployeePresence, EmployeePresence.employee_id == Employee.id)
                          .where(Employee.employee_code == code)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Employee not found")
    return row[0], row[1]


@router.get("", response_model=list[EmployeeOut])
def list_employees(active: bool | None = True, q: str | None = Query(default=None, max_length=100),
                   session: Session = Depends(get_session), _: AuthUser = Depends(current_user)):
    stmt = (select(Employee, EmployeePresence).outerjoin(EmployeePresence, EmployeePresence.employee_id == Employee.id)
            .order_by(Employee.employee_code))
    if active is not None:
        stmt = stmt.where(Employee.active.is_(active))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Employee.name.ilike(like), Employee.employee_code.ilike(like), Employee.department.ilike(like)))
    return [_out(e, p) for e, p in session.execute(stmt).all()]


@router.get("/{code}", response_model=EmployeeOut)
def get_employee(code: str, session: Session = Depends(get_session), _: AuthUser = Depends(current_user)):
    return _out(*_get(session, code))


@router.post("", response_model=EmployeeOut, status_code=status.HTTP_201_CREATED)
def create_employee(body: EmployeeCreate, request: Request, session: Session = Depends(get_session),
                    admin: AuthUser = Depends(require_admin)):
    if not SAFE_CODE.match(body.employee_code.strip()):
        raise HTTPException(422, "employee_code: letters, digits, _ . - only (max 64)")
    if session.scalar(select(Employee.id).where(Employee.employee_code == body.employee_code.strip())) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Employee code already exists")
    emp, _created = upsert_employee(session, body.employee_code, body.name, body.department, body.email)
    log_action(session, user_id=admin.id, action="employee_create", entity="employee", entity_id=emp.employee_code,
               ip=client_ip(request))
    return _out(emp, None)


@router.patch("/{code}", response_model=EmployeeOut)
def update_employee(code: str, body: EmployeeUpdate, request: Request, session: Session = Depends(get_session),
                    admin: AuthUser = Depends(require_admin)):
    emp, pres = _get(session, code)
    changes = body.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] is not None:
        emp.name = changes["name"].strip()
    if "department" in changes and changes["department"] is not None:
        emp.department = changes["department"].strip()
    if "email" in changes:
        emp.email = (changes["email"] or None)
    if "active" in changes and changes["active"] is not None:
        emp.active = changes["active"]
        emp.deleted_at = None if emp.active else datetime.now(timezone.utc)
    session.commit()
    log_action(session, user_id=admin.id, action="employee_update", entity="employee", entity_id=emp.employee_code,
               ip=client_ip(request), details={"fields": sorted(changes)})
    return _out(emp, pres)
