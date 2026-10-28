import socket
import threading
import time
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from vision.door.events import DoorEvent
from vision.transport import EventSender, Outbox, to_payload

T0 = datetime(2026, 3, 10, 9, 12, tzinfo=timezone.utc).timestamp()


def door_event(code="EMP1", direction="IN", at=T0, uid=None, conf=0.8, track=3):
    return DoorEvent(event_uid=uid or str(uuid4()), direction=direction, occurred_at=at, camera_id="cam-main",
                     track_id=track, employee_code=code, confidence=conf, resolved_after_s=0.4, reason="identified")


class FakePoster:
    def __init__(self, *statuses):
        self.statuses, self.calls = list(statuses), []

    def __call__(self, url, payload):
        self.calls.append((url, payload))
        s = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        if isinstance(s, Exception):
            raise s
        return s


def make(tmp_path, poster):
    ob = Outbox(tmp_path / "outbox.db")
    return ob, EventSender(ob, "http://backend:8000/", "k" * 40, poster=poster)


# ---- payload -------------------------------------------------------------------------------
def test_payload_for_identified_employee():
    kind, p = to_payload(door_event())
    assert kind == "event" and p["employee_code"] == "EMP1" and p["event_type"] == "IN"
    assert p["occurred_at"] == "2026-03-10T09:12:00+00:00" and p["track_id"] == 3 and 0 <= p["confidence"] <= 1
    assert "employee_code" in p and "direction" not in p


def test_payload_for_unknown_person_and_confidence_clamped():
    kind, p = to_payload(door_event(code=None, direction="OUT", conf=0.0))
    assert kind == "unknown" and p["direction"] == "OUT" and "employee_code" not in p
    assert to_payload(door_event(conf=1.7))[1]["confidence"] == 1.0
    assert to_payload(door_event(conf=-0.2))[1]["confidence"] == 0.0


def test_payload_validates_against_the_backend_contract():
    from contracts.events import MovementEventIn, UnknownEventIn
    MovementEventIn(**to_payload(door_event())[1])
    UnknownEventIn(**to_payload(door_event(code=None))[1])


# ---- outbox --------------------------------------------------------------------------------
def test_outbox_dedupes_orders_and_deletes(tmp_path):
    ob = Outbox(tmp_path / "o.db")
    assert ob.add("a", "event", {"n": 1}) and ob.add("b", "event", {"n": 2})
    assert not ob.add("a", "event", {"n": 1})
    assert [i.uid for i in ob.oldest()] == ["a", "b"] and ob.pending_count() == 2
    ob.delete(ob.oldest()[0].id)
    assert [i.uid for i in ob.oldest()] == ["b"]


def test_outbox_survives_a_restart(tmp_path):
    ob = Outbox(tmp_path / "o.db")
    ob.add("a", "event", {"n": 1}); ob.close()
    again = Outbox(tmp_path / "o.db")
    assert again.pending_count() == 1 and again.oldest()[0].payload == {"n": 1}


def test_dead_letter_moves_item(tmp_path):
    ob = Outbox(tmp_path / "o.db")
    ob.add("a", "event", {"n": 1})
    ob.dead_letter(ob.oldest()[0].id, "HTTP 422")
    assert ob.pending_count() == 0 and ob.dead_count() == 1


# ---- sender rules --------------------------------------------------------------------------
def test_success_delivers_in_order_and_empties_outbox(tmp_path):
    poster = FakePoster(200)
    ob, s = make(tmp_path, poster)
    for i, d in enumerate(["IN", "OUT", "IN"]):
        s.submit(door_event(direction=d, at=T0 + i, uid=f"u{i}"))
    assert s.send_once() == 3 and ob.pending_count() == 0
    assert [c[1]["event_uid"] for c in poster.calls] == ["u0", "u1", "u2"]
    assert poster.calls[0][0] == "http://backend:8000/internal/events"          # trailing slash handled


def test_unknown_person_goes_to_unknown_endpoint(tmp_path):
    poster = FakePoster(200)
    _, s = make(tmp_path, poster)
    s.submit(door_event(code=None))
    s.send_once()
    assert poster.calls[0][0].endswith("/internal/unknown-events")


def test_network_failure_keeps_everything_and_stops_the_batch(tmp_path):
    poster = FakePoster(ConnectionRefusedError("down"))
    ob, s = make(tmp_path, poster)
    for i in range(3):
        s.submit(door_event(uid=f"u{i}"))
    assert s.send_once() == 0 and ob.pending_count() == 3 and len(poster.calls) == 1   # did not hammer the dead server
    assert s.consecutive_failures == 1 and ob.oldest()[0].attempts == 1


def test_recovery_after_outage_delivers_the_backlog_in_order(tmp_path):
    poster = FakePoster(ConnectionRefusedError("down"), ConnectionRefusedError("down"), 200)
    ob, s = make(tmp_path, poster)
    for i in range(3):
        s.submit(door_event(uid=f"u{i}"))
    s.send_once(); s.send_once()
    assert ob.pending_count() == 3
    assert s.send_once() == 3 and ob.pending_count() == 0 and s.consecutive_failures == 0
    assert [c[1]["event_uid"] for c in poster.calls[2:]] == ["u0", "u1", "u2"]


@pytest.mark.parametrize("status", [500, 502, 503, 408, 429, 401, 403, 404])
def test_retryable_statuses_keep_the_event(tmp_path, status):
    ob, s = make(tmp_path, FakePoster(status))
    s.submit(door_event())
    assert s.send_once() == 0 and ob.pending_count() == 1 and ob.dead_count() == 0


@pytest.mark.parametrize("status", [400, 413, 422])
def test_permanent_rejections_go_to_dead_letter_and_do_not_block_the_queue(tmp_path, status):
    poster = FakePoster(status, 200)
    ob, s = make(tmp_path, poster)
    s.submit(door_event(uid="bad")); s.submit(door_event(uid="good"))
    assert s.send_once() == 1
    assert ob.dead_count() == 1 and ob.pending_count() == 0


def test_duplicate_submit_is_not_queued_twice(tmp_path):
    ob, s = make(tmp_path, FakePoster(200))
    ev = door_event()
    s.submit(ev); s.submit(ev)
    assert ob.pending_count() == 1


def test_backoff_grows_and_is_capped(tmp_path):
    _, s = make(tmp_path, FakePoster(200))
    s._max_backoff = 60
    values = []
    for n in range(1, 12):
        s.consecutive_failures = n
        values.append(s._backoff())
    assert values[0] == 2 and values == sorted(values) and max(values) == 60


def test_stop_reports_what_is_left(tmp_path):
    ob, s = make(tmp_path, FakePoster(ConnectionRefusedError("down")))
    s.submit(door_event())
    s.send_once()
    assert s.stop(flush_timeout_s=0.2) == 1


# ---- real HTTP against a live backend ---------------------------------------------------------
def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def live_backend(tmp_path):
    import uvicorn
    from backend.app.core.config import Settings
    from backend.app.database.base import Base
    from backend.app.database.session import make_engine, make_session_factory
    from backend.app.main import create_app
    from backend.app.services.employee_service import upsert_employee
    from backend.app.services.user_service import create_user

    engine = make_engine(f"sqlite:///{tmp_path / 'live.db'}")
    Base.metadata.create_all(engine)
    factory = make_session_factory(engine)
    with factory() as s:
        upsert_employee(s, "EMP1", "Akash D", "Data")
        create_user(s, "admin", "admin-password-1", "ADMIN")
    settings = Settings(database_url="x", jwt_secret="j" * 40, service_api_key="k" * 40)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(create_app(settings, factory), host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=5)


def test_real_http_delivery_end_to_end(tmp_path, live_backend):
    import json
    import urllib.request

    ob = Outbox(tmp_path / "outbox.db")
    sender = EventSender(ob, live_backend, "k" * 40)
    evs = [("IN", "09:12"), ("OUT", "13:04"), ("IN", "13:47"), ("OUT", "18:21")]
    for i, (d, hm) in enumerate(evs):
        h, m = map(int, hm.split(":"))
        sender.submit(door_event(direction=d, at=datetime(2026, 3, 10, h, m, tzinfo=timezone.utc).timestamp(), uid=f"00000000-0000-4000-8000-00000000000{i}"))
    sender.submit(door_event(code=None, direction="IN", uid="00000000-0000-4000-8000-0000000000aa"))
    assert sender.send_once() == 5 and ob.pending_count() == 0
    sender.submit(door_event(direction="IN", uid="00000000-0000-4000-8000-000000000000"))      # replay of an old uid
    assert sender.send_once() == 1                                                              # accepted as duplicate, not an error

    def get(path, token=None):
        req = urllib.request.Request(live_backend + path, headers={"Authorization": f"Bearer {token}"} if token else {})
        return json.load(urllib.request.urlopen(req, timeout=5))
    login = urllib.request.Request(live_backend + "/api/auth/login", method="POST", headers={"Content-Type": "application/json"},
                                   data=json.dumps({"username": "admin", "password": "admin-password-1"}).encode())
    token = json.load(urllib.request.urlopen(login, timeout=5))["access_token"]
    day = get("/api/attendance?date=2026-03-10", token)
    assert day["rows"][0]["total_inside_seconds"] == 8 * 3600 + 26 * 60      # times were sent as UTC, so same arithmetic
    assert len(get("/api/unknown-events", token)) == 1


def test_wrong_service_key_is_kept_for_retry_not_lost(tmp_path, live_backend):
    ob = Outbox(tmp_path / "outbox.db")
    sender = EventSender(ob, live_backend, "w" * 40)
    sender.submit(door_event())
    assert sender.send_once() == 0 and ob.pending_count() == 1 and ob.dead_count() == 0
