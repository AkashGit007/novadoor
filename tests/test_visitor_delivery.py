"""Robot side: a visitor record becomes the backend's JSON, is queued in a crash-safe outbox, and never stops the robot."""
import json
from dataclasses import asdict

from contracts.events import VisitorIn
from robot import phrases
from robot.config import ListenerConfig, PolicyConfig
from robot.dialogue import VisitorDialogue
from robot.greeter import Greeter
from robot.listener import ScriptedListener
from robot.names import NameBook
from robot.speaker import ConsoleSpeaker
from robot.visitors import VisitorLog
from vision.transport import EventSender, Outbox, visitor_to_payload

NOW = 1_800_000_000.0
FULL = {"visit_uid": "8f1a2b3c-0000-4000-8000-000000000001", "occurred_at": "2026-10-21T11:42:42+05:30", "name": "Raj",
        "purpose": "to meet mister sharma", "status": "complete", "event_uid": "t2", "camera_id": "c",
        "purpose_kind": "meeting", "host": "Mr Sharma"}
OLD = {k: FULL[k] for k in ("visit_uid", "occurred_at", "name", "purpose", "status", "event_uid", "camera_id")}   # robot before purpose_kind/host


class FakePoster:
    def __init__(self, *statuses):
        self.statuses, self.calls = list(statuses), []

    def __call__(self, url, payload):
        self.calls.append((url, payload))
        s = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        if isinstance(s, Exception):
            raise s
        return s


# ---- payload -------------------------------------------------------------------------------
def test_payload_matches_the_backend_contract():
    for rec in (FULL, OLD):
        kind, payload = visitor_to_payload(rec)
        assert kind == "visitor"
        VisitorIn(**payload)                                   # raises if the robot and backend ever disagree


def test_old_lines_send_null_for_the_new_fields():
    _, p = visitor_to_payload(OLD)
    assert p["purpose_kind"] is None and p["host"] is None and p["name"] == "Raj"


def test_a_visitor_with_no_name_and_empty_ids_is_still_valid():
    rec = dict(OLD, name=None, purpose=None, status="no_answer", event_uid="", camera_id="")
    VisitorIn(**visitor_to_payload(rec)[1])


# ---- sender --------------------------------------------------------------------------------
def make(tmp_path, poster):
    ob = Outbox(tmp_path / "robot_outbox.db")
    return ob, EventSender(ob, "http://backend:8000/", "k" * 40, poster=poster)


def test_visitor_goes_to_the_visitors_endpoint_and_leaves_the_outbox(tmp_path):
    poster = FakePoster(200)
    ob, s = make(tmp_path, poster)
    s.submit_visitor(FULL)
    assert ob.pending_count() == 1
    assert s.send_once() == 1 and ob.pending_count() == 0
    assert poster.calls[0][0] == "http://backend:8000/internal/visitors" and poster.calls[0][1]["name"] == "Raj"


def test_backend_down_keeps_the_visitor_queued_and_resubmitting_does_not_duplicate(tmp_path):
    poster = FakePoster(OSError("refused"), 200)
    ob, s = make(tmp_path, poster)
    s.submit_visitor(FULL)
    s.submit_visitor(FULL)                                     # same visit_uid: queued once
    assert ob.pending_count() == 1
    assert s.send_once() == 0 and ob.pending_count() == 1      # outage: kept
    assert s.send_once() == 1 and ob.pending_count() == 0      # back up: delivered


def test_rejected_visitor_is_dead_lettered_not_retried_forever(tmp_path):
    ob, s = make(tmp_path, FakePoster(422))
    s.submit_visitor(FULL)
    s.send_once()
    assert ob.pending_count() == 0 and ob.dead_count() == 1


# ---- greeter hook --------------------------------------------------------------------------
def make_greeter(tmp_path, notify):
    speaker = ConsoleSpeaker()
    cfg = ListenerConfig(retries=0, pause_after_speaking_s=0)
    dialogue = VisitorDialogue(speaker, ScriptedListener(["ravi", "delivery"]), cfg, sleep=lambda s: None)
    return Greeter(PolicyConfig(), speaker, dialogue, NameBook(tmp_path / "enroll"), VisitorLog(tmp_path / "visitors.jsonl"),
                   clock=lambda: NOW, notify=notify), speaker


UNKNOWN_IN = {"event_uid": "x9", "direction": "IN", "employee_code": None, "occurred_at": NOW - 1, "camera_id": "cam"}


def test_greeter_hands_the_finished_visitor_to_notify_after_saving_it(tmp_path):
    got = []
    g, _ = make_greeter(tmp_path, got.append)
    assert g.handle(UNKNOWN_IN) == "visitor"
    assert len(got) == 1 and got[0].name == "Ravi" and got[0].event_uid == "x9"
    saved = json.loads((tmp_path / "visitors.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert saved["visit_uid"] == got[0].visit_uid                                   # file and backend get the same id
    VisitorIn(**visitor_to_payload(asdict(got[0]))[1])


def test_a_failing_notify_never_stops_the_robot_and_the_file_still_has_the_visitor(tmp_path):
    def boom(rec):
        raise RuntimeError("backend exploded")
    g, speaker = make_greeter(tmp_path, boom)
    assert g.handle(UNKNOWN_IN) == "visitor"
    assert phrases.ASK_NAME in speaker.said
    assert (tmp_path / "visitors.jsonl").read_text(encoding="utf-8").strip()


def test_greeter_without_notify_behaves_as_before(tmp_path):
    g, _ = make_greeter(tmp_path, None)
    assert g.handle(UNKNOWN_IN) == "visitor"
