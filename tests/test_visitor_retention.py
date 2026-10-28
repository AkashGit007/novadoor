"""Retention: old visitors are deleted from the database and the local file; recent ones and unreadable lines are kept."""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from backend.app.database.models import AuditLog, Visitor
from backend.app.services.visitor_service import ingest_visitor, purge_visitors
from contracts.events import VisitorIn
from robot.visitors import VisitorLog

NOW = datetime(2026, 10, 21, 12, 0, tzinfo=timezone.utc)


def add(session, days_ago, name="V"):
    ingest_visitor(session, VisitorIn(visit_uid=uuid4(), occurred_at=NOW - timedelta(days=days_ago), name=name, status="complete"))


def test_purge_deletes_only_old_visitors_and_audits_the_count(session):
    add(session, 100, "Old"); add(session, 91, "Old2"); add(session, 10, "Recent")
    assert purge_visitors(session, NOW - timedelta(days=90)) == 2
    assert [v.name for v in session.scalars(select(Visitor))] == ["Recent"]
    log = session.scalars(select(AuditLog).where(AuditLog.action == "visitor_purge")).one()
    assert log.details["deleted"] == 2 and "Old" not in json.dumps(log.details)


def test_dry_run_changes_nothing(session):
    add(session, 100)
    assert purge_visitors(session, NOW - timedelta(days=90), dry_run=True) == 1
    assert len(session.scalars(select(Visitor)).all()) == 1
    assert session.scalars(select(AuditLog)).all() == []


def test_nothing_to_purge_writes_no_audit_row(session):
    add(session, 1)
    assert purge_visitors(session, NOW - timedelta(days=90)) == 0
    assert session.scalars(select(AuditLog)).all() == []


def line(days_ago, name):
    return json.dumps({"visit_uid": str(uuid4()), "occurred_at": (NOW - timedelta(days=days_ago)).isoformat(), "name": name})


def test_file_purge_keeps_recent_and_unreadable_lines(tmp_path):
    p = tmp_path / "visitors.jsonl"
    p.write_text("\n".join([line(100, "Old"), line(5, "Recent"), "not json at all", json.dumps({"name": "no time"}),
                            json.dumps({"occurred_at": "2020-01-01T00:00:00", "name": "naive time"})]) + "\n", encoding="utf-8")
    assert VisitorLog(p).purge_older_than(NOW - timedelta(days=90)) == 1
    text = p.read_text(encoding="utf-8")
    assert "Old" not in text and "Recent" in text and "not json at all" in text and "no time" in text and "naive time" in text


def test_file_purge_with_nothing_old_does_not_rewrite_and_missing_file_is_fine(tmp_path):
    p = tmp_path / "visitors.jsonl"
    p.write_text(line(1, "Recent") + "\n", encoding="utf-8")
    before = p.read_bytes()
    assert VisitorLog(p).purge_older_than(NOW - timedelta(days=90)) == 0 and p.read_bytes() == before
    assert VisitorLog(tmp_path / "nope.jsonl").purge_older_than(NOW) == 0
