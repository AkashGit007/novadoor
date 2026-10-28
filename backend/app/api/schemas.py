from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from contracts.events import Direction


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    username: str
    role: str


class MeOut(BaseModel):
    username: str
    role: str


class EmployeeCreate(BaseModel):
    employee_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    department: str = Field(default="", max_length=200)
    email: str | None = Field(default=None, max_length=320)


class EmployeeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    department: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=320)
    active: bool | None = None


class EmployeeOut(BaseModel):
    employee_code: str
    name: str
    department: str
    email: str | None
    active: bool
    presence_state: Literal["INSIDE", "OUTSIDE", "UNKNOWN"] = "UNKNOWN"
    presence_since: datetime | None = None


class AttendanceOut(BaseModel):
    attendance_date: date
    employee_code: str
    name: str
    department: str
    first_entry: datetime | None
    last_exit: datetime | None
    status: Literal["IN_PROGRESS", "COMPLETE", "NEEDS_REVIEW"]
    entries_count: int
    exits_count: int
    total_inside_seconds: int
    break_seconds: int
    needs_review: bool
    review_reasons: list[str]


class AttendanceDayOut(BaseModel):
    date: date
    timezone: str
    rows: list[AttendanceOut]


class SummaryOut(BaseModel):
    date: date
    timezone: str
    active_employees: int
    present: int
    absent: int
    inside_now: int
    needs_review: int
    unknown_events: int
    average_inside_seconds: int


class PresenceOut(BaseModel):
    employee_code: str
    name: str
    department: str
    since: datetime | None


class MovementOut(BaseModel):
    id: int
    employee_code: str
    name: str
    event_type: Direction
    occurred_at: datetime
    camera_id: str
    track_id: int
    confidence: float
    is_anomalous: bool
    anomaly_reason: str | None


class ManualEventIn(BaseModel):
    employee_code: str = Field(min_length=1, max_length=64)
    event_type: Direction
    occurred_at: datetime
    note: str = Field(min_length=3, max_length=300)      # why the admin is correcting the record (audited)


class UnknownEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    occurred_at: datetime
    camera_id: str
    direction: str | None
    confidence: float
    reason: str
    reviewed: bool


class UnknownReviewIn(BaseModel):
    reviewed: bool = True


class IngestOut(BaseModel):
    status: str
    event_id: int | None = None


class VisitorOut(BaseModel):
    id: int
    occurred_at: datetime
    name: str | None
    purpose: str | None
    purpose_kind: str | None
    host: str | None
    status: str
    camera_id: str
    attended: bool
    attended_at: datetime | None
    attended_by: str | None          # username of the staff member who marked it


class VisitorAttendIn(BaseModel):
    attended: bool = True            # false = undo


class WaitingOut(BaseModel):
    date: date
    waiting: int                     # today's visitors not yet marked attended
