"""Employee records. Codes are the join key with face enrollment (data/enrollment/<CODE>/)."""
from __future__ import annotations

import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database.models import Employee

SAFE_CODE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")     # same rule as the enrollment gallery


def normalise_code(code: str) -> str:
    code = code.strip()
    if not SAFE_CODE.match(code):
        raise ValueError(f"invalid employee code {code!r}: letters, digits, _ . - only (max 64)")
    return code


def upsert_employee(session: Session, code: str, name: str, department: str = "", email: str | None = None) -> tuple[Employee, bool]:
    """Create or update an employee (and reactivate a soft-deleted one). Returns (employee, created)."""
    code = normalise_code(code)
    if not name.strip():
        raise ValueError("name is required")
    emp = session.scalar(select(Employee).where(Employee.employee_code == code))
    created = emp is None
    if created:
        emp = Employee(employee_code=code, name=name.strip(), department=department.strip(), email=email or None)
        session.add(emp)
    else:
        emp.name, emp.department = name.strip(), department.strip()
        if email:
            emp.email = email
        emp.active, emp.deleted_at = True, None
    session.commit()
    return emp, created


def deactivate_employee(session: Session, code: str) -> bool:
    emp = session.scalar(select(Employee).where(Employee.employee_code == code))
    if emp is None:
        return False
    emp.active, emp.deleted_at = False, datetime.now(timezone.utc)
    session.commit()
    return True


def rename_employee(session: Session, code: str, name: str, department: str | None = None) -> Employee | None:
    """Change an employee's name (and department when given). Returns None if the code is unknown. Attendance history is kept."""
    code = normalise_code(code)
    if not name.strip():
        raise ValueError("name is required")
    emp = session.scalar(select(Employee).where(Employee.employee_code == code))
    if emp is None:
        return None
    emp.name = name.strip()
    if department is not None:
        emp.department = department.strip()
    session.commit()
    return emp
