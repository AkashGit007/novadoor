"""Visitor ingestion: the robot's conversation, stored so staff can see and attend to it."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from contracts.events import VisitorIn

from ..database.models import AuditLog, Visitor
from .event_service import IngestResult, IngestStatus, _insert


def ingest_visitor(session: Session, v: VisitorIn) -> IngestResult:
    """Store one visitor (idempotent on visit_uid, so the robot's outbox can retry forever). Commits."""
    try:
        res = session.execute(_insert(session)(Visitor).values(
            visit_uid=v.visit_uid, occurred_at=v.occurred_at.astimezone(timezone.utc),
            name=(v.name or "").strip() or None, purpose=(v.purpose or "").strip() or None,
            purpose_kind=v.purpose_kind, host=(v.host or "").strip() or None, status=v.status,
            event_uid=v.event_uid, camera_id=v.camera_id, attended=False)
            .on_conflict_do_nothing(index_elements=["visit_uid"]).returning(Visitor.id))
        row = res.first()          # RETURNING, not rowcount: rowcount is unreliable for this statement on PostgreSQL
        session.commit()
        if row is None:
            return IngestResult(IngestStatus.DUPLICATE)
        return IngestResult(IngestStatus.CREATED, event_id=row[0])
    except Exception:
        session.rollback()
        raise


def purge_visitors(session: Session, older_than: datetime, *, dry_run: bool = False) -> int:
    """Delete visitors recorded before older_than (timezone-aware). Returns how many match. Commits unless dry_run.

    The audit record keeps only the count and the cutoff, never a name or purpose.
    """
    cutoff = older_than.astimezone(timezone.utc)
    try:
        n = session.scalar(select(func.count()).select_from(Visitor).where(Visitor.occurred_at < cutoff)) or 0
        if n and not dry_run:
            session.execute(delete(Visitor).where(Visitor.occurred_at < cutoff))
            session.add(AuditLog(user_id=None, action="visitor_purge", entity="visitor",
                                 details={"deleted": n, "older_than": cutoff.isoformat()}))
            session.commit()
        return n
    except Exception:
        session.rollback()
        raise
