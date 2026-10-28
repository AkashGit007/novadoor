"""Database schema. All timestamps are timestamptz (UTC). attendance_date is the OFFICE-local date."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON, BigInteger, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index,
    Integer, LargeBinary, String, UniqueConstraint, Uuid, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

JsonType = JSON().with_variant(JSONB(), "postgresql")
# BigInteger primary keys must still autoincrement on SQLite (tests), which only does so for INTEGER.
BigPk = BigInteger().with_variant(Integer(), "sqlite")


def _now_col(**kw):
    return mapped_column(DateTime(timezone=True), server_default=func.now(), **kw)


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    department: Mapped[str] = mapped_column(String(200), default="", server_default="")
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = _now_col(onupdate=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # soft delete


class FaceEmbedding(Base):
    """NOT USED today. Face templates live in data/enrollment/<CODE>/embeddings.enc (AES-GCM, vision/recognition/crypto.py). Kept for a possible later move into the database: encrypt before storing."""
    __tablename__ = "face_embeddings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), index=True)
    embedding: Mapped[bytes] = mapped_column(LargeBinary)
    embedding_dim: Mapped[int] = mapped_column(Integer)
    model_name: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(100), default="", server_default="")
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = _now_col(onupdate=func.now())


class Camera(Base):
    __tablename__ = "cameras"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    camera_key: Mapped[str] = mapped_column(String(64), unique=True)     # e.g. "cam-main", as the vision worker sends it
    name: Mapped[str] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(200), default="", server_default="")
    camera_type: Mapped[str] = mapped_column(String(32), default="webcam", server_default="webcam")
    stream_secret_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)  # never store RTSP passwords here
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    config_json: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = _now_col()


class MovementEvent(Base):
    __tablename__ = "movement_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('IN','OUT')", name="event_type"),
        Index("ix_movement_events_employee_occurred", "employee_id", "occurred_at"),
        Index("ix_movement_events_attendance_date", "attendance_date"),
        Index("ix_movement_events_camera_occurred", "camera_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    event_uid: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)       # idempotency key
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    event_type: Mapped[str] = mapped_column(String(3))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attendance_date: Mapped[date] = mapped_column(Date)
    camera_id: Mapped[str] = mapped_column(String(64))
    track_id: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[float] = mapped_column(Float)
    is_anomalous: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    anomaly_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = _now_col()


class Attendance(Base):
    """One row per employee per office day. Everything except the keys is DERIVED from movement_events."""
    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("employee_id", "attendance_date", name="employee_day"),
        CheckConstraint("attendance_status IN ('IN_PROGRESS','COMPLETE','NEEDS_REVIEW')", name="status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), index=True)
    attendance_date: Mapped[date] = mapped_column(Date, index=True)
    first_entry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_exit: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attendance_status: Mapped[str] = mapped_column(String(16), default="COMPLETE", server_default="COMPLETE")
    entries_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    exits_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    total_time_inside_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    break_seconds: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    review_reasons: Mapped[list | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = _now_col()
    updated_at: Mapped[datetime] = _now_col(onupdate=func.now())


class EmployeePresence(Base):
    """Projection: where each employee is right now. Rebuildable from movement_events."""
    __tablename__ = "employee_presence"
    __table_args__ = (CheckConstraint("state IN ('INSIDE','OUTSIDE','UNKNOWN')", name="state"),)

    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(String(8), default="UNKNOWN", server_default="UNKNOWN")
    since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_id: Mapped[int | None] = mapped_column(BigPk, nullable=True)
    updated_at: Mapped[datetime] = _now_col(onupdate=func.now())


class UnknownEvent(Base):
    __tablename__ = "unknown_events"
    __table_args__ = (CheckConstraint("direction IS NULL OR direction IN ('IN','OUT')", name="direction"),)

    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    event_uid: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    camera_id: Mapped[str] = mapped_column(String(64))
    direction: Mapped[str | None] = mapped_column(String(3), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    reason: Mapped[str] = mapped_column(String(128), default="unknown_person", server_default="unknown_person")
    snapshot_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    snapshot_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = _now_col()


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('ADMIN','VIEWER')", name="role"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))     # argon2 (Phase 6)
    role: Mapped[str] = mapped_column(String(10), default="VIEWER", server_default="VIEWER")
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = _now_col()


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    at: Mapped[datetime] = _now_col()
    details: Mapped[dict | None] = mapped_column(JsonType, nullable=True)


class Visitor(Base):
    """A person the robot spoke to at the entrance. TEXT only: never audio, never a face image.

    Written by the robot greeter (POST /internal/visitors). Staff mark a visitor as attended from the dashboard.
    `visit_uid` is the idempotency key, so the robot's outbox can retry safely.
    """
    __tablename__ = "visitors"

    id: Mapped[int] = mapped_column(BigPk, primary_key=True)
    visit_uid: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)           # None: the visitor gave no name
    purpose: Mapped[str | None] = mapped_column(String(500), nullable=True)        # what the visitor said, cleaned
    purpose_kind: Mapped[str | None] = mapped_column(String(32), nullable=True)    # none|interview|delivery|service|meeting|other
    host: Mapped[str | None] = mapped_column(String(200), nullable=True)          # who they came to meet, if they said
    status: Mapped[str] = mapped_column(String(32))                                # complete|name_only|no_purpose|no_answer
    event_uid: Mapped[str] = mapped_column(String(64), default="", server_default="")   # the door crossing that triggered it
    camera_id: Mapped[str] = mapped_column(String(64), default="", server_default="")
    attended: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    attended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attended_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = _now_col()
