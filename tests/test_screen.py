import json
import threading
import urllib.request

from robot.config import RobotConfig
from robot.screen import ScreenSpeaker, StatePublisher, read_state, start_screen_server
from robot.speaker import ConsoleSpeaker


def test_publish_and_read(tmp_path):
    p = tmp_path / "s.json"
    pub = StatePublisher(p, clock=lambda: 100.0)
    pub.publish("Good morning, Akash.")
    assert read_state(p, now=105.0) == {"mode": "say", "seq": 1, "text": "Good morning, Akash."}
    assert read_state(p, now=120.0)["mode"] == "idle"          # shown for 12 s, then idle
    assert read_state(p, now=50.0)["mode"] == "idle"           # a time in the past of the write is ignored


def test_sequence_increases(tmp_path):
    pub = StatePublisher(tmp_path / "s.json", clock=lambda: 1.0)
    pub.publish("a"); pub.publish("b")
    assert json.loads((tmp_path / "s.json").read_text())["seq"] == 2


def test_missing_or_corrupt_state_is_idle(tmp_path):
    assert read_state(tmp_path / "none.json")["mode"] == "idle"
    (tmp_path / "bad.json").write_text("{oops")
    assert read_state(tmp_path / "bad.json")["mode"] == "idle"


def test_screen_speaker_publishes_and_speaks(tmp_path):
    inner = ConsoleSpeaker()
    ScreenSpeaker(inner, StatePublisher(tmp_path / "s.json")).say("Hello Akash")
    assert inner.said == ["Hello Akash"]
    assert json.loads((tmp_path / "s.json").read_text())["text"] == "Hello Akash"


def test_screen_failure_never_silences_the_robot(tmp_path):
    class Broken:
        def publish(self, text): raise RuntimeError("disk gone")
    inner = ConsoleSpeaker()
    ScreenSpeaker(inner, Broken()).say("Still talking")
    assert inner.said == ["Still talking"]


def test_unwritable_state_path_does_not_raise(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    StatePublisher(blocker / "sub" / "s.json").publish("hi")     # parent is a file: write fails, logged only


def test_server_serves_page_and_state(tmp_path):
    p = tmp_path / "s.json"
    srv = start_screen_server(p, port=0, title="Acme <b>Ltd</b>")
    try:
        port = srv.server_address[1]
        StatePublisher(p).publish("Welcome, <script>alert(1)</script>")
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
        assert "Acme &lt;b&gt;Ltd&lt;/b&gt;" in page and "<b>Ltd</b>" not in page
        assert "textContent" in page and "innerHTML" not in page      # spoken text is never inserted as HTML
        state = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/state").read())
        assert state["mode"] == "say" and "alert(1)" in state["text"]
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/etc/passwd")
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 404
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.shutdown()


def test_config_default_off():
    assert RobotConfig().screen.enabled is False


def test_demo_event_script_writes_in_then_out(tmp_path):
    import subprocess, sys
    f = tmp_path / "e.jsonl"
    subprocess.run([sys.executable, "scripts/send_demo_event.py", "E001", "OUT", "--ago-hours", "8", "--file", str(f)], check=True)
    rows = [json.loads(l) for l in f.read_text().splitlines()]
    assert [r["direction"] for r in rows] == ["IN", "OUT"] and rows[1]["occurred_at"] - rows[0]["occurred_at"] > 7.9 * 3600


# ---------- typing on the screen ----------
import queue
import time as _time
import urllib.error

from robot.listener import Listener, ScriptedListener
from robot.screen import ScreenListener


def _post(port, text):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/answer", data=json.dumps({"text": text}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    return urllib.request.urlopen(req).status


class SlowMic(Listener):
    def __init__(self, text=None, delay=0.0, boom=False):
        self.text, self.delay, self.boom = text, delay, boom

    def listen(self, timeout_s):
        _time.sleep(self.delay)
        if self.boom:
            raise RuntimeError("no microphone")
        return self.text


def test_ask_mode_is_visible_then_hidden(tmp_path):
    p = tmp_path / "s.json"
    pub = StatePublisher(p)
    pub.publish("What is your name?")
    pub.set_ask(5)
    assert read_state(p)["mode"] == "ask"          # stays up longer than the normal 12 s rule
    assert read_state(p, now=_time.time() + 8, show_for_s=1)["mode"] == "idle"
    pub.set_ask(0)
    assert read_state(p, show_for_s=12)["mode"] == "say"


def test_typed_answer_over_http_reaches_the_listener(tmp_path):
    p = tmp_path / "s.json"
    answers = queue.Queue()
    pub = StatePublisher(p)
    srv = start_screen_server(p, port=0, answers=answers)
    try:
        port = srv.server_address[1]
        pub.publish("May I know your name?")
        lst = ScreenListener(SlowMic(None, delay=0.2), pub, answers, typed_window_s=5)
        threading.Timer(0.3, lambda: _post(port, "Ravi Kumar")).start()
        assert lst.listen(1.0) == "Ravi Kumar"
        assert read_state(p)["mode"] != "ask"      # box is hidden again afterwards
    finally:
        srv.shutdown()


def test_stray_post_when_nobody_asked_is_rejected(tmp_path):
    p = tmp_path / "s.json"
    answers = queue.Queue()
    srv = start_screen_server(p, port=0, answers=answers)
    try:
        StatePublisher(p).publish("Good morning")
        try:
            _post(srv.server_address[1], "hello")
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 409
        assert answers.empty()
    finally:
        srv.shutdown()


def test_bad_post_bodies_are_rejected(tmp_path):
    p = tmp_path / "s.json"
    pub = StatePublisher(p)
    pub.publish("Name?"); pub.set_ask(5)
    srv = start_screen_server(p, port=0, answers=queue.Queue())
    try:
        port = srv.server_address[1]
        for body in (b"not json", b"[]", b"", b"x" * 5000):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/answer", data=body, method="POST")
            try:
                urllib.request.urlopen(req)
                assert False
            except urllib.error.HTTPError as e:
                assert e.code in (400, 411)
    finally:
        srv.shutdown()


def test_microphone_answer_wins_when_first(tmp_path):
    pub = StatePublisher(tmp_path / "s.json")
    lst = ScreenListener(SlowMic("Priya"), pub, queue.Queue(), typed_window_s=3)
    assert lst.listen(1.0) == "Priya"


def test_broken_microphone_still_allows_typing(tmp_path):
    answers = queue.Queue()
    lst = ScreenListener(SlowMic(boom=True), StatePublisher(tmp_path / "s.json"), answers, typed_window_s=3)
    threading.Timer(0.3, lambda: answers.put("Amit")).start()
    assert lst.listen(1.0) == "Amit"


def test_nobody_answers_returns_none(tmp_path):
    lst = ScreenListener(SlowMic(None), StatePublisher(tmp_path / "s.json"), queue.Queue(), typed_window_s=0.5)
    assert lst.listen(0.2) is None


def test_old_typed_text_is_not_reused_for_the_next_question(tmp_path):
    answers = queue.Queue()
    answers.put("stale")
    lst = ScreenListener(SlowMic("Real"), StatePublisher(tmp_path / "s.json"), answers, typed_window_s=2)
    assert lst.listen(1.0) == "Real"


def test_page_has_typing_box_and_no_innerhtml(tmp_path):
    srv = start_screen_server(tmp_path / "s.json", port=0, answers=queue.Queue())
    try:
        page = urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/").read().decode()
        assert 'id="ans"' in page and "/answer" in page and "innerHTML" not in page
    finally:
        srv.shutdown()
