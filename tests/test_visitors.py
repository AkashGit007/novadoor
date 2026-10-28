"""Visitors: robot -> /internal/visitors -> database -> /api/visitors -> mark attended."""
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.core.config import Settings
from backend.app.database.models import AuditLog, Visitor
from backend.app.main import create_app
from backend.app.services.user_service import create_user
from backend.app.services.visitor_service import ingest_visitor
from contracts.events import VisitorIn

IST = ZoneInfo("Asia/Kolkata")
SETTINGS = Settings(database_url="unused", jwt_secret="j" * 40, service_api_key="k" * 40)
KEY = {"X-Service-Key": "k" * 40}
DAY = "2026-03-10"


def visit(when="2026-03-10T10:30:00+05:30", **kw):
    body = {"visit_uid": str(uuid4()), "occurred_at": when, "name": "Ravi Kumar", "purpose": "an interview",
            "purpose_kind": "interview", "host": None, "status": "complete", "event_uid": "ev1", "camera_id": "cam-main"}
    body.update(kw)
    return body


@pytest.fixture
def client(factory):
    s = factory()
    create_user(s, "admin", "admin-password-1", "ADMIN")
    create_user(s, "viewer", "viewer-password-1", "VIEWER")
    s.close()
    with TestClient(create_app(SETTINGS, factory)) as c:
        yield c


def login(client, user):
    r = client.post("/api/auth/login", json={"username": user, "password": f"{user}-password-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def admin(client):
    return login(client, "admin")


@pytest.fixture
def viewer(client):
    return login(client, "viewer")


# ---------------------------------------------------------------- ingestion
def test_robot_posts_a_visitor_and_staff_see_it(client, admin):
    body = visit(host="Mr Sharma", purpose_kind="meeting", purpose="meet mister sharma")
    r = client.post("/internal/visitors", json=body, headers=KEY)
    assert r.status_code == 200 and r.json()["status"] == "created" and r.json()["event_id"]
    rows = client.get(f"/api/visitors?date={DAY}", headers=admin).json()
    assert len(rows) == 1
    v = rows[0]
    assert (v["name"], v["host"], v["purpose_kind"], v["status"]) == ("Ravi Kumar", "Mr Sharma", "meeting", "complete")
    assert v["attended"] is False and v["attended_at"] is None and v["attended_by"] is None


def test_same_visit_sent_twice_is_stored_once(client, admin):
    body = visit()
    assert client.post("/internal/visitors", json=body, headers=KEY).json()["status"] == "created"
    again = client.post("/internal/visitors", json=body, headers=KEY).json()
    assert again["status"] == "duplicate" and again["event_id"] is None
    assert len(client.get(f"/api/visitors?date={DAY}", headers=admin).json()) == 1


def test_visitor_who_gave_no_name_is_still_recorded(client, admin):
    r = client.post("/internal/visitors", json=visit(name=None, purpose=None, purpose_kind=None, status="no_answer"), headers=KEY)
    assert r.status_code == 200
    v = client.get(f"/api/visitors?date={DAY}", headers=admin).json()[0]
    assert v["name"] is None and v["status"] == "no_answer"


def test_blank_strings_are_stored_as_missing(client, admin):
    client.post("/internal/visitors", json=visit(name="   ", host=""), headers=KEY)
    v = client.get(f"/api/visitors?date={DAY}", headers=admin).json()[0]
    assert v["name"] is None and v["host"] is None


def test_older_robot_lines_without_new_fields_are_accepted(client):
    body = {"visit_uid": str(uuid4()), "occurred_at": "2026-03-10T10:30:00+05:30", "name": "Jay",
            "purpose": "roaming", "status": "complete"}
    assert client.post("/internal/visitors", json=body, headers=KEY).status_code == 200


def test_bad_visitors_are_rejected_with_422(client):
    assert client.post("/internal/visitors", json=visit(when="2026-03-10T10:30:00"), headers=KEY).status_code == 422   # no time zone
    assert client.post("/internal/visitors", json=visit(status=""), headers=KEY).status_code == 422
    assert client.post("/internal/visitors", json=visit(visit_uid="not-a-uuid"), headers=KEY).status_code == 422
    assert client.post("/internal/visitors", json=visit(name="x" * 201), headers=KEY).status_code == 422


def test_service_key_and_login_are_required(client, viewer):
    assert client.post("/internal/visitors", json=visit()).status_code == 401
    assert client.post("/internal/visitors", json=visit(), headers={"X-Service-Key": "wrong" * 9}).status_code == 401
    assert client.get("/api/visitors").status_code == 401
    assert client.get("/api/visitors/waiting").status_code == 401
    assert client.patch("/api/visitors/1", json={}).status_code == 401


def test_service_layer_is_idempotent(factory):
    s = factory()
    v = VisitorIn(**visit())
    assert ingest_visitor(s, v).status.value == "created"
    assert ingest_visitor(s, v).status.value == "duplicate"
    assert len(s.scalars(select(Visitor)).all()) == 1
    s.close()


# ---------------------------------------------------------------- listing
def test_list_is_per_office_day_newest_first(client, admin):
    client.post("/internal/visitors", json=visit("2026-03-10T09:00:00+05:30", name="Early"), headers=KEY)
    client.post("/internal/visitors", json=visit("2026-03-10T23:30:00+05:30", name="Late"), headers=KEY)
    client.post("/internal/visitors", json=visit("2026-03-11T00:30:00+05:30", name="Next day"), headers=KEY)
    tenth = client.get("/api/visitors?date=2026-03-10", headers=admin).json()
    assert [v["name"] for v in tenth] == ["Late", "Early"]
    assert [v["name"] for v in client.get("/api/visitors?date=2026-03-11", headers=admin).json()] == ["Next day"]


def test_filter_waiting_and_attended(client, admin):
    client.post("/internal/visitors", json=visit(name="A"), headers=KEY)
    client.post("/internal/visitors", json=visit(name="B"), headers=KEY)
    first = client.get(f"/api/visitors?date={DAY}", headers=admin).json()[0]
    client.patch(f"/api/visitors/{first['id']}", json={"attended": True}, headers=admin)
    waiting = client.get(f"/api/visitors?date={DAY}&attended=false", headers=admin).json()
    done = client.get(f"/api/visitors?date={DAY}&attended=true", headers=admin).json()
    assert len(waiting) == 1 and len(done) == 1 and done[0]["id"] == first["id"] and waiting[0]["id"] != first["id"]


def test_viewer_can_read_but_not_mark(client, admin, viewer):
    client.post("/internal/visitors", json=visit(), headers=KEY)
    rows = client.get(f"/api/visitors?date={DAY}", headers=viewer)
    assert rows.status_code == 200 and len(rows.json()) == 1
    assert client.patch(f"/api/visitors/{rows.json()[0]['id']}", json={"attended": True}, headers=viewer).status_code == 403


# ---------------------------------------------------------------- attended
def test_mark_attended_records_who_and_when_and_is_audited(client, admin, factory):
    client.post("/internal/visitors", json=visit(), headers=KEY)
    vid = client.get(f"/api/visitors?date={DAY}", headers=admin).json()[0]["id"]
    r = client.patch(f"/api/visitors/{vid}", json={"attended": True}, headers=admin)
    body = r.json()
    assert r.status_code == 200 and body["attended"] is True and body["attended_by"] == "admin" and body["attended_at"]
    s = factory()
    log = s.scalars(select(AuditLog).where(AuditLog.action == "visitor_attended")).all()
    assert len(log) == 1 and log[0].entity_id == str(vid) and not log[0].details      # no visitor words in the audit trail
    s.close()


def test_marking_twice_changes_nothing_and_undo_clears(client, admin, factory):
    client.post("/internal/visitors", json=visit(), headers=KEY)
    vid = client.get(f"/api/visitors?date={DAY}", headers=admin).json()[0]["id"]
    first = client.patch(f"/api/visitors/{vid}", json={"attended": True}, headers=admin).json()
    second = client.patch(f"/api/visitors/{vid}", json={"attended": True}, headers=admin).json()
    assert first["attended_at"] == second["attended_at"]
    s = factory()
    assert len(s.scalars(select(AuditLog).where(AuditLog.action == "visitor_attended")).all()) == 1
    s.close()
    undone = client.patch(f"/api/visitors/{vid}", json={"attended": False}, headers=admin).json()
    assert undone["attended"] is False and undone["attended_at"] is None and undone["attended_by"] is None


def test_default_body_means_attended(client, admin):
    client.post("/internal/visitors", json=visit(), headers=KEY)
    vid = client.get(f"/api/visitors?date={DAY}", headers=admin).json()[0]["id"]
    assert client.patch(f"/api/visitors/{vid}", json={}, headers=admin).json()["attended"] is True


def test_unknown_visitor_is_404(client, admin):
    assert client.patch("/api/visitors/99999", json={"attended": True}, headers=admin).status_code == 404


def test_waiting_count_covers_today_only(client, admin):
    now = datetime.now(IST)
    client.post("/internal/visitors", json=visit(now.isoformat(), name="Today 1"), headers=KEY)
    client.post("/internal/visitors", json=visit(now.isoformat(), name="Today 2"), headers=KEY)
    client.post("/internal/visitors", json=visit((now - timedelta(days=3)).isoformat(), name="Old"), headers=KEY)
    assert client.get("/api/visitors/waiting", headers=admin).json()["waiting"] == 2
    today_rows = client.get("/api/visitors", headers=admin).json()
    client.patch(f"/api/visitors/{today_rows[0]['id']}", json={"attended": True}, headers=admin)
    assert client.get("/api/visitors/waiting", headers=admin).json()["waiting"] == 1
