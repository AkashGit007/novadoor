import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.api.live import event_stream, format_sse
from backend.app.core.config import Settings
from backend.app.database.models import AuditLog, UnknownEvent
from backend.app.main import create_app
from backend.app.services.broadcaster import Broadcaster
from backend.app.services.employee_service import upsert_employee
from backend.app.services.user_service import create_user

IST = ZoneInfo("Asia/Kolkata")
DAY = datetime(2026, 3, 10, tzinfo=IST)           # comfortably in the past
DAY_ISO = "2026-03-10"
SETTINGS = Settings(database_url="unused", jwt_secret="j" * 40, service_api_key="k" * 40)
KEY = {"X-Service-Key": "k" * 40}


def ts(hhmm: str) -> str:
    h, m = map(int, hhmm.split(":"))
    return DAY.replace(hour=h, minute=m).isoformat()


def mov(code="EMP1", hhmm="09:12", typ="IN", uid=None, **kw):
    return {"event_uid": str(uuid4()) if uid is None else uid, "employee_code": code, "event_type": typ,
            "occurred_at": ts(hhmm), "camera_id": "cam-main", "track_id": 1, "confidence": 0.8, **kw}


@pytest.fixture
def client(factory):
    s = factory()
    create_user(s, "admin", "admin-password-1", "ADMIN")
    create_user(s, "viewer", "viewer-password-1", "VIEWER")
    upsert_employee(s, "EMP1", "Akash D", "Data")
    upsert_employee(s, "EMP2", "Riya S", "Ops")
    s.close()
    with TestClient(create_app(SETTINGS, factory)) as c:
        yield c


def login(client, user="admin", pw=None):
    pw = pw or f"{user}-password-1"
    r = client.post("/api/auth/login", json={"username": user, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def admin(client):
    return login(client, "admin")


@pytest.fixture
def viewer(client):
    return login(client, "viewer")


# ---------------------------------------------------------------- health & auth
def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok", "database": "ok"}


def test_login_ok_and_me(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin-password-1"})
    body = r.json()
    assert r.status_code == 200 and body["role"] == "ADMIN" and body["expires_in"] == 3600
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json() == {"username": "admin", "role": "ADMIN"}


def test_login_failures_look_identical(client):
    wrong_pw = client.post("/api/auth/login", json={"username": "admin", "password": "nope-nope-nope"})
    no_user = client.post("/api/auth/login", json={"username": "ghost", "password": "nope-nope-nope"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()


def test_login_throttled_after_repeated_failures(client):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "admin", "password": "bad-bad-bad-1"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin-password-1"}).status_code == 429


def test_disabled_user_loses_access_immediately(client, factory, admin):
    from backend.app.database.models import User
    s = factory(); s.execute(User.__table__.update().where(User.username == "admin").values(active=False)); s.commit(); s.close()
    assert client.get("/api/auth/me", headers=admin).status_code == 401


@pytest.mark.parametrize("path", ["/api/employees", "/api/attendance", "/api/events", "/api/presence",
                                  "/api/dashboard/summary", "/api/unknown-events", "/api/live"])
def test_endpoints_require_login(client, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer garbage"}).status_code == 401


# ---------------------------------------------------------------- roles
def test_viewer_can_read_but_not_write(client, viewer):
    assert client.get("/api/employees", headers=viewer).status_code == 200
    assert client.get("/api/attendance", headers=viewer).status_code == 200
    assert client.post("/api/employees", headers=viewer, json={"employee_code": "X1", "name": "X"}).status_code == 403
    assert client.patch("/api/employees/EMP1", headers=viewer, json={"name": "Y"}).status_code == 403
    assert client.post("/api/events/manual", headers=viewer, json={}).status_code in (403, 422)
    assert client.get("/api/unknown-events", headers=viewer).status_code == 403


# ---------------------------------------------------------------- employees
def test_employee_crud_and_audit(client, admin, factory):
    r = client.post("/api/employees", headers=admin, json={"employee_code": "EMP3", "name": "New Person", "department": "HR"})
    assert r.status_code == 201 and r.json()["employee_code"] == "EMP3" and r.json()["presence_state"] == "UNKNOWN"
    assert client.post("/api/employees", headers=admin, json={"employee_code": "EMP3", "name": "Dup"}).status_code == 409
    assert client.post("/api/employees", headers=admin, json={"employee_code": "bad code!", "name": "X"}).status_code == 422
    r = client.patch("/api/employees/EMP3", headers=admin, json={"name": "Renamed", "active": False})
    assert r.json()["name"] == "Renamed" and r.json()["active"] is False
    codes = [e["employee_code"] for e in client.get("/api/employees", headers=admin).json()]
    assert "EMP3" not in codes                                              # inactive hidden by default
    assert "EMP3" in [e["employee_code"] for e in client.get("/api/employees?active=false", headers=admin).json()]
    assert client.get("/api/employees/NOPE", headers=admin).status_code == 404
    s = factory()
    actions = [a.action for a in s.scalars(select(AuditLog))]
    s.close()
    assert "employee_create" in actions and "employee_update" in actions and "login" in actions


def test_employee_search(client, admin):
    names = [e["name"] for e in client.get("/api/employees?q=riya", headers=admin).json()]
    assert names == ["Riya S"]


# ---------------------------------------------------------------- ingest
def test_internal_endpoints_need_the_service_key(client, admin):
    assert client.post("/internal/events", json=mov()).status_code == 401
    assert client.post("/internal/events", json=mov(), headers={"X-Service-Key": "wrong" * 10}).status_code == 401
    assert client.post("/internal/events", json=mov(), headers=admin).status_code == 401      # a user token is not a service key


def test_ingest_full_day_and_read_back(client, admin):
    for hhmm, typ in [("09:12", "IN"), ("13:04", "OUT"), ("13:47", "IN"), ("18:21", "OUT")]:
        r = client.post("/internal/events", json=mov(hhmm=hhmm, typ=typ), headers=KEY)
        assert r.status_code == 200 and r.json()["status"] == "created"
    day = client.get(f"/api/attendance?date={DAY_ISO}", headers=admin).json()
    assert day["timezone"] == "Asia/Kolkata" and len(day["rows"]) == 1
    row = day["rows"][0]
    assert row["employee_code"] == "EMP1" and row["total_inside_seconds"] == 8 * 3600 + 26 * 60
    assert row["break_seconds"] == 43 * 60 and row["status"] == "COMPLETE" and not row["needs_review"]
    assert row["first_entry"].startswith("2026-03-10T03:42:00")                   # 09:12 IST in UTC
    hist = client.get("/api/attendance/EMP1?from=2026-03-01&to=2026-03-31", headers=admin).json()
    assert len(hist) == 1 and hist[0]["attendance_date"] == DAY_ISO
    evs = client.get(f"/api/events?date={DAY_ISO}&code=EMP1", headers=admin).json()
    assert [e["event_type"] for e in evs] == ["OUT", "IN", "OUT", "IN"]            # newest first


def test_ingest_is_idempotent(client):
    e = mov()
    assert client.post("/internal/events", json=e, headers=KEY).json()["status"] == "created"
    r = client.post("/internal/events", json=e, headers=KEY)
    assert r.status_code == 200 and r.json()["status"] == "duplicate"


def test_ingest_rejects_bad_payloads(client):
    naive = mov(); naive["occurred_at"] = "2026-03-10T09:12:00"
    assert client.post("/internal/events", json=naive, headers=KEY).status_code == 422
    assert client.post("/internal/events", json=mov(confidence=3.0), headers=KEY).status_code == 422
    assert client.post("/internal/events", json=mov(typ="SIDEWAYS"), headers=KEY).status_code == 422
    assert client.post("/internal/events", json={"employee_code": "EMP1"}, headers=KEY).status_code == 422


def test_unregistered_code_and_unknown_person(client, admin):
    r = client.post("/internal/events", json=mov(code="NOBODY"), headers=KEY)
    assert r.status_code == 200 and r.json()["status"] == "unregistered_employee"
    u = {"event_uid": str(uuid4()), "occurred_at": ts("11:00"), "camera_id": "cam-main", "direction": "IN"}
    assert client.post("/internal/unknown-events", json=u, headers=KEY).json()["status"] == "created"
    assert client.post("/internal/unknown-events", json=u, headers=KEY).json()["status"] == "duplicate"
    items = client.get("/api/unknown-events", headers=admin).json()
    assert len(items) == 2 and {i["reason"].split(":")[0] for i in items} == {"unregistered_employee_code", "unknown_person"}


def test_review_unknown_event(client, admin):
    u = {"event_uid": str(uuid4()), "occurred_at": ts("11:00"), "camera_id": "cam-main"}
    client.post("/internal/unknown-events", json=u, headers=KEY)
    uid = client.get("/api/unknown-events", headers=admin).json()[0]["id"]
    assert client.patch(f"/api/unknown-events/{uid}", headers=admin, json={"reviewed": True}).json()["reviewed"] is True
    assert client.get("/api/unknown-events?reviewed=false", headers=admin).json() == []
    assert client.patch("/api/unknown-events/99999", headers=admin, json={}).status_code == 404


# ---------------------------------------------------------------- dashboard, presence
def test_summary_and_presence(client, admin):
    now = datetime.now(timezone.utc)
    today_events = [
        {**mov("EMP1", typ="IN"), "occurred_at": (now - timedelta(minutes=30)).isoformat()},
        {**mov("EMP2", typ="IN"), "occurred_at": (now - timedelta(minutes=20)).isoformat()},
        {**mov("EMP2", typ="OUT"), "occurred_at": (now - timedelta(minutes=10)).isoformat()}]
    for e in today_events:
        assert client.post("/internal/events", json=e, headers=KEY).status_code == 200
    s = client.get("/api/dashboard/summary", headers=admin).json()
    assert s["active_employees"] == 2 and s["present"] == 2 and s["absent"] == 0 and s["inside_now"] == 1
    inside = client.get("/api/presence", headers=admin).json()
    assert [p["employee_code"] for p in inside] == ["EMP1"]
    emp = {e["employee_code"]: e for e in client.get("/api/employees", headers=admin).json()}
    assert emp["EMP1"]["presence_state"] == "INSIDE" and emp["EMP2"]["presence_state"] == "OUTSIDE"


def test_summary_for_empty_past_day(client, admin):
    s = client.get("/api/dashboard/summary?date=2020-01-01", headers=admin).json()
    assert s["present"] == 0 and s["absent"] == 2 and s["average_inside_seconds"] == 0


def test_bad_dates_and_ranges_rejected(client, admin):
    assert client.get("/api/attendance?date=not-a-date", headers=admin).status_code == 422
    assert client.get("/api/attendance/EMP1?from=2026-03-10&to=2026-03-01", headers=admin).status_code == 422
    assert client.get("/api/attendance/EMP1?from=2020-01-01&to=2026-01-01", headers=admin).status_code == 422
    assert client.get("/api/attendance/NOPE", headers=admin).status_code == 404


# ---------------------------------------------------------------- manual correction
def test_manual_event_fixes_a_missing_out_and_is_audited(client, admin, factory):
    client.post("/internal/events", json=mov(hhmm="09:00", typ="IN"), headers=KEY)
    assert client.get(f"/api/attendance?date={DAY_ISO}", headers=admin).json()["rows"][0]["status"] == "NEEDS_REVIEW"
    r = client.post("/api/events/manual", headers=admin, json={
        "employee_code": "EMP1", "event_type": "OUT", "occurred_at": ts("18:00"), "note": "Forgot to badge out, confirmed by manager"})
    assert r.status_code == 201
    row = client.get(f"/api/attendance?date={DAY_ISO}", headers=admin).json()["rows"][0]
    assert row["status"] == "COMPLETE" and row["total_inside_seconds"] == 9 * 3600
    s = factory()
    log = s.scalar(select(AuditLog).where(AuditLog.action == "manual_event"))
    s.close()
    assert log.details["note"].startswith("Forgot") and log.user_id is not None


def test_manual_event_validation(client, admin):
    base = {"employee_code": "EMP1", "event_type": "IN", "note": "test correction"}
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert client.post("/api/events/manual", headers=admin, json={**base, "occurred_at": future}).status_code == 422
    assert client.post("/api/events/manual", headers=admin, json={**base, "occurred_at": "2026-03-10T09:00:00"}).status_code == 422
    assert client.post("/api/events/manual", headers=admin, json={**base, "occurred_at": ts("09:00"), "employee_code": "NOPE"}).status_code == 404
    assert client.post("/api/events/manual", headers=admin, json={**base, "occurred_at": ts("09:00"), "note": "x"}).status_code == 422


# ---------------------------------------------------------------- live stream
def test_broadcaster_delivers_published_events():
    async def run():
        b = Broadcaster()
        q = b.subscribe()
        b.publish({"type": "movement", "n": 1})
        return await asyncio.wait_for(q.get(), 1), b.subscriber_count
    event, count = asyncio.run(run())
    assert event == {"type": "movement", "n": 1} and count == 1


def test_broadcaster_publish_from_another_thread_and_slow_client():
    import threading

    async def run():
        b = Broadcaster(queue_size=2)
        q = b.subscribe()
        t = threading.Thread(target=lambda: [b.publish({"type": "m", "n": i}) for i in range(5)])
        t.start(); t.join()
        await asyncio.sleep(0.05)
        return [q.get_nowait()["n"] for _ in range(q.qsize())]
    assert asyncio.run(run()) == [3, 4]           # oldest dropped, newest kept


def test_sse_stream_format_and_cleanup():
    class FakeRequest:
        async def is_disconnected(self):
            return True

    async def run():
        b = Broadcaster()
        q = b.subscribe()
        b.publish({"type": "movement", "name": "Akash"})
        gen = event_stream(FakeRequest(), q, b, keepalive_s=0.05)
        first = await gen.__anext__()
        second = await gen.__anext__()
        third = None
        try:
            await gen.__anext__()                 # idle -> keepalive timeout -> disconnected -> stream ends
        except StopAsyncIteration:
            third = "ended"
        return first, second, third, b.subscriber_count
    first, second, third, subs = asyncio.run(run())
    assert first.startswith("retry: 3000")
    assert second == 'event: movement\ndata: {"type":"movement","name":"Akash"}\n\n'
    assert third == "ended" and subs == 0


def test_ingest_publishes_to_subscribers(client):
    async def run():
        b = client.app.state.broadcaster
        q = b.subscribe()
        await asyncio.to_thread(lambda: client.post("/internal/events", json=mov(), headers=KEY))
        return await asyncio.wait_for(q.get(), 2)
    ev = asyncio.run(run())
    assert ev["type"] == "movement" and ev["name"] == "Akash D" and ev["event_type"] == "IN" and ev["anomalous"] is False


def test_format_sse_is_single_message():
    assert format_sse({"type": "unknown"}).count("\n\n") == 1


def test_cors_only_allows_configured_origins(client):
    ok = client.options("/api/employees", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    bad = client.options("/api/employees", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers
