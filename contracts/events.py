"""Event schemas shared by the vision worker and the backend.

The vision worker only knows employee CODES (what enrollment stores, e.g. EMP0042); the backend
maps a code to its employee row. Database ids never leave the backend.
"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator


class Direction(StrEnum):
    IN = "IN"
    OUT = "OUT"


def _require_tz(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timestamp must be timezone-aware")
    return value


class MovementEventIn(BaseModel):
    """A recognized employee crossing the door line."""

    event_uid: UUID = Field(default_factory=uuid4)  # idempotency key
    employee_code: str = Field(min_length=1, max_length=64)
    event_type: Direction
    occurred_at: datetime
    camera_id: str = Field(min_length=1, max_length=64)
    track_id: int
    confidence: float = Field(ge=0.0, le=1.0)

    _tz = field_validator("occurred_at")(_require_tz)


class UnknownEventIn(BaseModel):
    """An unrecognized person crossing the door line."""

    event_uid: UUID = Field(default_factory=uuid4)
    occurred_at: datetime
    camera_id: str = Field(min_length=1, max_length=64)
    direction: Direction | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    _tz = field_validator("occurred_at")(_require_tz)


class VisitorIn(BaseModel):
    """A visitor the robot talked to at the entrance. Text only: never audio, never a face image."""

    visit_uid: UUID = Field(default_factory=uuid4)          # idempotency key
    occurred_at: datetime
    name: str | None = Field(default=None, max_length=200)  # None: the visitor gave no name
    purpose: str | None = Field(default=None, max_length=500)
    purpose_kind: str | None = Field(default=None, max_length=32)
    host: str | None = Field(default=None, max_length=200)
    status: str = Field(min_length=1, max_length=32)        # complete | name_only | no_purpose | no_answer
    event_uid: str = Field(default="", max_length=64)       # the door event that triggered the conversation
    camera_id: str = Field(default="", max_length=64)

    _tz = field_validator("occurred_at")(_require_tz)
