import json
import os
import stat
import sys

import pytest

from robot import phrases
from robot.config import ListenerConfig, PolicyConfig, SpeakerConfig, load_robot_config
from robot.dialogue import VisitorDialogue, clean_purpose, extract_name
from robot.greeter import Greeter
from robot.listener import ScriptedListener
from robot.purpose import classify_purpose, extract_host
from robot.names import NameBook
from robot.speaker import CommandSpeaker, ConsoleSpeaker, clean_text
from robot.tail import follow
from robot.visitors import VisitorLog

NOW = 1_800_000_000.0     # fixed "current time"; the hour comes from the timezone below


def ist_hour(ts: float) -> int:
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(ts, ZoneInfo("Asia/Kolkata")).hour


# ---------- phrases ----------
def test_part_of_day_and_wording():
    assert phrases.welcome("Akash", 9) == "Good morning, Akash. Welcome!"
    assert phrases.welcome("Akash", 14).startswith("Good afternoon")
    assert phrases.welcome(None, 19) == "Good evening. Welcome!"
    assert phrases.goodbye("Akash", 18) == "Goodbye, Akash. Have a good evening."
    assert phrases.goodbye("Akash", 10) == "Goodbye, Akash. Have a great day."


# ---------- understanding answers ----------
@pytest.mark.parametrize("said,expected", [
    ("my name is ravi kumar", "Ravi Kumar"),
    ("I am Priya", "Priya"),
    ("hello my name is amit sir", "Amit"),
    ("this is john", "John"),
    ("suresh", "Suresh"),
    ("MY NAME IS ANITA", "Anita"),
    ("O'Brien", "O'Brien"),
])
def test_extract_name(said, expected):
    assert extract_name(said) == expected


@pytest.mark.parametrize("said", ["hiii", "hello", "hey there", "say something", "what is your name", "yes", "testing"])
def test_greetings_and_questions_are_not_names(said):
    assert extract_name(said) is None


def test_names_that_start_like_greetings_still_work():
    assert extract_name("Hiten") == "Hiten" and extract_name("my name is hiral shah") == "Hiral Shah"
    assert extract_name("Dolly") == "Dolly" and extract_name("Howard") == "Howard"


@pytest.mark.parametrize("said", [None, "", "   ", "I would like to know where the washroom is please",
                                  "ravi 123", "a b c d e", "rm -rf /"])
def test_extract_name_rejects_non_names(said):
    assert extract_name(said) is None


def test_clean_purpose():
    assert clean_purpose("I am here for an interview") == "an interview"
    assert clean_purpose("i'm here to meet mister sharma") == "meet mister sharma"
    assert clean_purpose("delivery") == "delivery"
    assert clean_purpose("") is None and clean_purpose(None) is None
    assert len(clean_purpose("x" * 500)) == 200


# ---------- speaking ----------
def test_clean_text_removes_control_characters_and_caps_length():
    assert clean_text("hi\nthere\x00") == "hi there"
    assert len(clean_text("a" * 1000)) == 240


def test_espeak_gets_text_on_stdin_not_on_the_command_line():
    calls = []
    sp = CommandSpeaker(SpeakerConfig(engine="espeak"), runner=lambda cmd, stdin, t: calls.append((cmd, stdin, t)))
    sp.say("-rf Hello")
    cmd, stdin, _ = calls[0]
    assert cmd[0] == "espeak-ng" and "--stdin" in cmd and "-rf Hello" not in cmd
    assert stdin == b"-rf Hello"


def test_windows_voice_gets_text_on_stdin():
    calls = []
    sp = CommandSpeaker(SpeakerConfig(engine="windows"), runner=lambda cmd, stdin, t: calls.append((cmd, stdin)))
    sp.say("Hello Jay")
    cmd, stdin = calls[0]
    assert cmd[0] == "powershell" and "System.Speech" in cmd[-1] and stdin == b"Hello Jay"
    assert "Hello Jay" not in cmd[-1]                    # the spoken text is never pasted into the script


@pytest.mark.parametrize("said,kind,host", [
    ("nothing, I was just roaming around", "none", None),          # the sentence from the first real test
    ("no reason", "none", None),
    ("I don't know", "none", None),
    ("an interview", "interview", None),
    ("I have come for a job interview at 11", "interview", None),
    ("delivery", "delivery", None),
    ("swiggy order", "delivery", None),
    ("AC repair", "service", None),
    ("meeting", "meeting", None),
    ("to meet mister sharma", "meeting", "Mr Sharma"),
    ("I am here to see Priya Nair", "meeting", "Priya Nair"),
    ("meeting with Dr Rao", "meeting", "Dr Rao"),
    ("to meet someone from HR", "meeting", None),
    ("collecting my documents", "other", None),
    ("", "none", None), (None, "none", None),
])
def test_classify_purpose(said, kind, host):
    assert classify_purpose(said) == (kind, host)


def test_extract_host_ignores_non_names():
    assert extract_host("meeting with the manager") is None
    assert extract_host("see you later") is None or extract_host("see you later") == ""


def test_closing_lines_fit_the_reason():
    assert "interview" in phrases.closing("Ravi", "interview")
    assert "reception" in phrases.closing("Ravi", "delivery")
    assert "meet Mr Sharma" in phrases.closing("Ravi", "meeting", "Mr Sharma")
    assert "private" not in phrases.closing("Ravi", "none") and "reception" in phrases.closing("Ravi", "none")
    for kind in ("none", "interview", "delivery", "meeting", "service", "other"):
        assert "let the team know" not in phrases.closing("Ravi", kind)     # we do not promise what is not built
    assert "Custom wait." in phrases.closing("Ravi", "other", handoff="Custom wait.")


def test_piper_speaks_through_aplay():
    calls = []
    sp = CommandSpeaker(SpeakerConfig(engine="piper"), runner=lambda cmd, stdin, t: calls.append(cmd))
    sp.say("Hello")
    assert calls[0][0] == "piper" and calls[1][0] == "aplay"


def test_missing_speech_program_does_not_crash():
    def boom(cmd, stdin, t):
        raise FileNotFoundError("espeak-ng")
    CommandSpeaker(SpeakerConfig(engine="espeak"), runner=boom).say("Hello")     # logs, returns


# ---------- the visitor conversation ----------
def make_dialogue(answers, retries=1):
    speaker = ConsoleSpeaker()
    cfg = ListenerConfig(retries=retries, pause_after_speaking_s=0)
    return speaker, VisitorDialogue(speaker, ScriptedListener(answers), cfg, sleep=lambda s: None)


def test_full_conversation(capsys):
    speaker, d = make_dialogue(["my name is ravi kumar", "I am here for an interview"])
    rec = d.run("ev1", "cam-main")
    assert (rec.name, rec.purpose, rec.status) == ("Ravi Kumar", "an interview", "complete")
    assert rec.purpose_kind == "interview"
    assert rec.event_uid == "ev1" and rec.camera_id == "cam-main"
    assert speaker.said == [phrases.ASK_NAME, phrases.ask_purpose("Ravi Kumar"), phrases.closing("Ravi Kumar", "interview")]


def test_name_is_asked_again_once_then_gives_up():
    speaker, d = make_dialogue([None, None])
    rec = d.run("ev1", "cam")
    assert rec.status == "no_answer" and rec.name is None
    assert speaker.said == [phrases.ASK_NAME, phrases.ASK_NAME_AGAIN, phrases.NO_ANSWER]


def test_retry_succeeds_on_second_attempt():
    speaker, d = make_dialogue([None, "priya", "meeting"])
    rec = d.run("ev1", "cam")
    assert rec.name == "Priya" and rec.purpose == "meeting"
    assert phrases.ASK_NAME_AGAIN in speaker.said


def test_missing_purpose_is_recorded_as_name_only():
    speaker, d = make_dialogue(["amit", None, None])
    rec = d.run("ev1", "cam")
    assert rec.status == "name_only" and rec.purpose is None and rec.purpose_kind == "none"
    assert speaker.said[-1] == phrases.closing("Amit", "none")


def test_no_real_purpose_gets_a_polite_redirect_and_its_own_status():
    speaker, d = make_dialogue(["this is jay", "nothing, I was just roaming around"])
    rec = d.run("ev1", "cam")
    assert rec.status == "no_purpose" and rec.purpose_kind == "none" and rec.name == "Jay"
    assert "reception" in speaker.said[-1] and "noted your reason" not in speaker.said[-1]


def test_meeting_visitor_is_told_who_they_are_meeting_and_host_is_logged():
    speaker, d = make_dialogue(["priya", "to meet mister sharma"])
    rec = d.run("ev1", "cam")
    assert rec.host == "Mr Sharma" and rec.purpose_kind == "meeting" and "meet Mr Sharma" in speaker.said[-1]


# ---------- visitor log ----------
def test_visitor_log_writes_json_lines_with_private_permissions(tmp_path):
    _, d = make_dialogue(["ravi", "delivery"])
    log = VisitorLog(tmp_path / "sub" / "visitors.jsonl")
    log.append(d.run("ev1", "cam"))
    log.append(d.run("ev2", "cam"))
    path = tmp_path / "sub" / "visitors.jsonl"
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    assert len(lines) == 2 and lines[0]["name"] == "Ravi" and "audio" not in lines[0]
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


# ---------- names ----------
def test_namebook_priority_and_safety(tmp_path):
    (tmp_path / "E001").mkdir()
    (tmp_path / "E001" / "meta.json").write_text(json.dumps({"code": "E001", "name": "Akash Dhamecha"}))
    (tmp_path / "E002").mkdir()
    (tmp_path / "E002" / "meta.json").write_text(json.dumps({"name": "Sunita", "spoken_name": "Suneeta"}))
    book = NameBook(tmp_path, {"E003": "Override"})
    assert book.name_for("E001") == "Akash Dhamecha"
    assert book.name_for("E002") == "Suneeta"            # spoken_name beats name
    assert book.name_for("E003") == "Override"           # config override needs no folder
    assert NameBook(tmp_path, {"E001": "Aakash"}).name_for("E001") == "Aakash"
    assert book.name_for("E999") is None and book.name_for(None) is None
    assert book.name_for("../etc") is None               # unsafe code never touches the file system
    (tmp_path / "E001" / "meta.json").write_text(json.dumps({"name": "Akash D"}))
    assert book.name_for("E001") == "Akash D"            # reads fresh: renames apply without restart


# ---------- greeter policy ----------
class Clock:
    def __init__(self, t=NOW):
        self.t = t

    def __call__(self):
        return self.t


def make_greeter(tmp_path, answers=(), clock=None, **policy):
    (tmp_path / "enroll" / "E001").mkdir(parents=True)
    (tmp_path / "enroll" / "E001" / "meta.json").write_text(json.dumps({"name": "Akash"}))
    speaker = ConsoleSpeaker()
    cfg = ListenerConfig(retries=0, pause_after_speaking_s=0)
    dialogue = VisitorDialogue(speaker, ScriptedListener(list(answers)), cfg, sleep=lambda s: None)
    clock = clock or Clock()
    g = Greeter(PolicyConfig(**policy), speaker, dialogue, NameBook(tmp_path / "enroll"),
                VisitorLog(tmp_path / "visitors.jsonl"), clock=clock)
    return g, speaker, clock


def ev(direction="IN", code="E001", age=1.0, uid="u1", at=NOW):
    return {"event_uid": uid, "direction": direction, "employee_code": code, "occurred_at": at - age, "camera_id": "cam"}


def test_known_person_is_greeted_by_name(tmp_path):
    g, sp, _ = make_greeter(tmp_path)
    assert g.handle(ev()) == "greeted"
    assert sp.said == [phrases.welcome("Akash", ist_hour(NOW))]


def test_goodbye_on_out_and_can_be_turned_off(tmp_path):
    g, sp, _ = make_greeter(tmp_path)
    assert g.handle(ev("OUT")) == "goodbye" and "Goodbye, Akash" in sp.said[0]
    g2, sp2, _ = make_greeter(tmp_path / "b", goodbye=False)
    assert g2.handle(ev("OUT")) == "skip:goodbye_off" and sp2.said == []


def test_cooldown_stops_repeat_greetings_but_not_the_other_direction(tmp_path):
    g, sp, clock = make_greeter(tmp_path, greet_cooldown_s=120)
    assert g.handle(ev()) == "greeted"
    clock.t += 30
    assert g.handle(ev(at=clock.t)) == "skip:cooldown"
    assert g.handle(ev("OUT", at=clock.t)) == "goodbye"
    clock.t += 200
    assert g.handle(ev(at=clock.t)) == "greeted"


def test_person_without_a_known_name_still_gets_a_welcome(tmp_path):
    g, sp, _ = make_greeter(tmp_path)
    g.handle(ev(code="E777"))
    assert "Akash" not in sp.said[0] and "Welcome" in sp.said[0]


def test_stale_and_broken_events_are_ignored(tmp_path):
    g, sp, _ = make_greeter(tmp_path, max_event_age_s=30)
    assert g.handle(ev(age=300)) == "skip:stale"
    assert g.handle({"direction": "IN"}) == "skip:bad_event"
    assert g.handle({"direction": "SIDEWAYS", "occurred_at": NOW}) == "skip:bad_event"
    assert g.handle({"direction": "IN", "occurred_at": "soon"}) == "skip:bad_event"
    assert sp.said == []


def test_unknown_in_starts_the_visitor_conversation_and_is_logged(tmp_path):
    g, sp, _ = make_greeter(tmp_path, answers=["ravi", "delivery"])
    assert g.handle(ev(code=None, uid="x9")) == "visitor"
    assert sp.said[0] == phrases.ASK_NAME
    rec = json.loads((tmp_path / "visitors.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert rec["name"] == "Ravi" and rec["purpose"] == "delivery" and rec["event_uid"] == "x9"


def test_unknown_out_is_silent(tmp_path):
    g, sp, _ = make_greeter(tmp_path)
    assert g.handle(ev("OUT", code=None)) == "skip:unknown_out" and sp.said == []


def test_unknown_crossing_during_the_conversation_is_not_a_second_visitor(tmp_path):
    clock = Clock()
    g, sp, _ = make_greeter(tmp_path, answers=["ravi", "delivery"], clock=clock)
    queued = ev(code=None, age=2, uid="late")            # crossed 2 s ago, i.e. while we were talking
    assert g.handle(ev(code=None, uid="first")) == "visitor"
    clock.t += 1
    assert g.handle(queued) == "skip:same_visitor"


def test_visitor_cooldown_then_new_visitor(tmp_path):
    clock = Clock()
    g, sp, _ = make_greeter(tmp_path, answers=["ravi", "delivery", "sita", "meeting"], clock=clock, visitor_cooldown_s=60)
    assert g.handle(ev(code=None, uid="a")) == "visitor"
    clock.t += 10
    assert g.handle({**ev(code=None, uid="b"), "occurred_at": clock.t - 1}) == "skip:visitor_cooldown"
    clock.t += 100
    assert g.handle({**ev(code=None, uid="c"), "occurred_at": clock.t - 1}) == "visitor"


# ---------- following the event file ----------
def test_follow_reads_only_new_lines_and_waits_for_complete_ones(tmp_path):
    p = tmp_path / "events.jsonl"
    p.write_text(json.dumps({"n": 0}) + "\n")             # old line: must not be replayed
    got, step = [], {"i": 0}

    def sleep(_):
        step["i"] += 1
        with p.open("ab") as f:
            if step["i"] == 1:
                f.write(b'{"n": 1}\n{"n": ')              # one full line and half of the next
            elif step["i"] == 2:
                f.write(b'2}\nnot json\n{"n": 3}\n')

    for obj in follow(p, sleep=sleep, stop=lambda: step["i"] > 4):
        got.append(obj["n"])
    assert got == [1, 2, 3]                               # half line completed, damaged line skipped


def test_follow_from_start_and_missing_file(tmp_path):
    p = tmp_path / "later.jsonl"
    seen = {"i": 0}

    def sleep(_):
        seen["i"] += 1
        if seen["i"] == 1:
            p.write_text(json.dumps({"n": 7}) + "\n")

    out = list(follow(p, from_start=True, sleep=sleep, stop=lambda: seen["i"] > 2))
    assert out == [{"n": 7}]


# ---------- config ----------
def test_config_defaults_and_overrides(tmp_path):
    assert load_robot_config(tmp_path / "nope.yaml").speaker.engine == "espeak"
    f = tmp_path / "r.yaml"
    f.write_text("speaker:\n  engine: console\nspoken_names:\n  E001: Aakash\n")
    c = load_robot_config(f)
    assert c.speaker.engine == "console" and c.spoken_names == {"E001": "Aakash"} and c.policy.goodbye


def test_shipped_robot_yaml_is_valid():
    from pathlib import Path
    cfg = load_robot_config(Path(__file__).resolve().parent.parent / "config" / "robot.yaml")
    assert cfg.timezone and cfg.listener.engine in ("vosk", "typed")   # typed = laptop test settings, vosk = the Pi


def test_run_greeter_replay_with_console_hardware(tmp_path, monkeypatch, capsys):
    """End to end without audio: replay an event file through the real script."""
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    events = tmp_path / "events.jsonl"
    events.write_text(json.dumps({"event_uid": "1", "direction": "IN", "occurred_at": 0, "camera_id": "c",
                                  "employee_code": None}) + "\n")      # time 0 = very old: replay must still speak
    spec = importlib.util.spec_from_file_location("run_greeter", root / "scripts" / "run_greeter.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["run_greeter", "--speaker", "console", "--listener", "typed", "--replay", str(events),
                                      "--config", str(root / "config" / "robot.yaml")])
    answers = iter(["ravi", "delivery"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(mod, "follow", lambda *a, **k: iter(json.loads(l) for l in events.read_text().splitlines()))
    assert mod.main() == 0
    out = capsys.readouterr().out
    assert "ROBOT: Hello, welcome!" in out and "Thank you, Ravi" in out
    assert (tmp_path / "data" / "visitors.jsonl").is_file()
