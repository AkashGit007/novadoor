"""Telling the host their visitor has arrived (optional webhook)."""
import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.core.config import ConfigError, Settings
from backend.app.main import create_app
from backend.app.services import notifier
from backend.app.services.notifier import build_message, notify_host, url_problem
from robot import phrases

KEY = {"X-Service-Key": "k" * 40}


def test_message_has_name_host_purpose_and_is_cleaned():
    m = build_message("Ravi\nKumar", "Priya\x00 Sharma", "project discussion")
    assert m == "Visitor at the entrance: Ravi Kumar is here to meet Priya  Sharma. Purpose: project discussion."
    assert build_message(None, "Priya", None) == "Visitor at the entrance: A visitor is here to meet Priya."
    assert len(build_message("x" * 500, "y" * 500, "z" * 900)) < 500


def test_url_rules():
    assert url_problem("") is None and url_problem("https://hooks.example.com/abc") is None
    assert url_problem("http://127.0.0.1:9000/x") is None
    assert url_problem("http://evil.example.com/x") is not None and url_problem("ftp://x") is not None


def test_nothing_is_sent_without_url_or_host():
    sent = []
    assert notify_host("", "Ravi", "Priya", None, sender=lambda u, p: sent.append(p)) is None
    assert notify_host("https://h.example.com/x", "Ravi", None, None, sender=lambda u, p: sent.append(p)) is None
    assert notify_host("https://h.example.com/x", "Ravi", "  ", None, sender=lambda u, p: sent.append(p)) is None
    assert notify_host("http://evil.example.com/x", "Ravi", "Priya", None, sender=lambda u, p: sent.append(p)) is None
    assert sent == []


def test_sends_slack_teams_and_discord_keys():
    sent = []
    t = notify_host("https://h.example.com/x", "Ravi", "Priya", "interview", sender=lambda u, p: sent.append((u, p)))
    t.join(2)
    assert sent[0][0] == "https://h.example.com/x" and sent[0][1]["text"] == sent[0][1]["content"]
    assert "Priya" in sent[0][1]["text"]


def test_a_failing_webhook_never_raises():
    def boom(u, p): raise OSError("network down")
    notify_host("https://h.example.com/x", "Ravi", "Priya", None, sender=boom).join(2)


def test_bad_webhook_url_stops_the_server_from_starting():
    s = Settings(jwt_secret="j" * 40, service_api_key="k" * 40, host_notify_webhook_url="http://evil.example.com/x")
    with pytest.raises(ConfigError):
        s.validate_for_serving()
    Settings(jwt_secret="j" * 40, service_api_key="k" * 40, host_notify_webhook_url="https://hooks.example.com/x").validate_for_serving()


def test_real_http_post_and_redirect_is_refused():
    got = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path == "/redir":
                self.send_response(302); self.send_header("Location", "http://127.0.0.1:1/"); self.end_headers(); return
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        def log_message(self, *a): pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        notify_host(f"http://127.0.0.1:{port}/hook", "Ravi", "Priya", "meeting").join(3)
        assert got and "Priya" in got[0]["text"]
        with pytest.raises(OSError):
            notifier._post(f"http://127.0.0.1:{port}/redir", {"text": "x"})
    finally:
        srv.shutdown()


# ---------- through the real API ----------
def _client(factory, url):
    s = Settings(database_url="unused", jwt_secret="j" * 40, service_api_key="k" * 40, host_notify_webhook_url=url)
    return TestClient(create_app(s, factory))


def _body(**kw):
    b = {"visit_uid": str(uuid4()), "occurred_at": "2026-03-10T10:30:00+05:30", "name": "Ravi Kumar",
         "purpose": "meet priya sharma", "purpose_kind": "meeting", "host": "Priya Sharma", "status": "complete",
         "event_uid": "e", "camera_id": "cam"}
    b.update(kw)
    return b


def test_api_notifies_once_for_a_new_visitor_with_a_host(factory, monkeypatch):
    calls = []
    monkeypatch.setattr(notifier, "_post", lambda url, payload, timeout_s=5.0: calls.append((url, payload)))
    with _client(factory, "https://hooks.example.com/x") as c:
        body = _body()
        assert c.post("/internal/visitors", json=body, headers=KEY).json()["status"] == "created"
        assert c.post("/internal/visitors", json=body, headers=KEY).json()["status"] == "duplicate"   # robot retry: no second message
    for t in threading.enumerate():
        if t.name == "host-notify":
            t.join(2)
    assert len(calls) == 1 and "Priya Sharma" in calls[0][1]["text"]


def test_api_does_not_notify_without_host_or_without_url(factory, monkeypatch):
    calls = []
    monkeypatch.setattr(notifier, "_post", lambda *a, **k: calls.append(a))
    with _client(factory, "https://hooks.example.com/x") as c:
        c.post("/internal/visitors", json=_body(host=None, purpose_kind="delivery", purpose="a delivery"), headers=KEY)
    with _client(factory, "") as c:
        c.post("/internal/visitors", json=_body(), headers=KEY)
    for t in threading.enumerate():
        if t.name == "host-notify":
            t.join(2)
    assert calls == []


def test_api_still_stores_the_visitor_when_the_webhook_is_down(factory, monkeypatch):
    def boom(*a, **k): raise OSError("down")
    monkeypatch.setattr(notifier, "_post", boom)
    with _client(factory, "https://hooks.example.com/x") as c:
        r = c.post("/internal/visitors", json=_body(), headers=KEY)
        assert r.status_code == 200 and r.json()["status"] == "created"


# ---------- robot wording ----------
def test_robot_only_promises_when_enabled():
    plain = phrases.closing("Ravi", "meeting", "Priya")
    assert "letting" not in plain and "know" not in plain
    on = phrases.closing("Ravi", "meeting", "Priya", notify_host=True)
    assert "letting Priya know" in on
    assert "letting" not in phrases.closing("Ravi", "delivery", None, notify_host=True)     # no host: no promise
    assert "letting" not in phrases.closing("Ravi", "meeting", None, notify_host=True)
