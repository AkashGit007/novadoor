import random
from datetime import datetime
from zoneinfo import ZoneInfo

from robot import smalltalk as st
from robot.config import ListenerConfig, PolicyConfig, RobotConfig
from robot.dialogue import VisitorDialogue
from robot.greeter import Greeter
from robot.listener import ScriptedListener
from robot.names import NameBook
from robot.smalltalk import Composer, duration_words
from robot.speaker import ConsoleSpeaker
from robot.visitors import VisitorLog

TZ = ZoneInfo("Asia/Kolkata")


def ts(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=TZ).timestamp()


TUE = (2026, 10, 20)      # Tuesday
MON = (2026, 10, 19)
FRI = (2026, 10, 23)


def comp(**kw):
    return Composer("Asia/Kolkata", rng=random.Random(1), **kw)


def test_duration_words_rounds_to_five_minutes():
    assert duration_words(6 * 3600 + 18 * 60) == "6 hours 20 minutes"
    assert duration_words(3600) == "1 hour"
    assert duration_words(45 * 60) == "45 minutes"
    assert duration_words(10) == "a few minutes"


def test_goodbye_quotes_hours_only_inside_time_and_not_breaks():
    c = comp()
    c.welcome("E1", "Akash", ts(*TUE, 9, 30))
    c.goodbye("E1", "Akash", ts(*TUE, 13))           # 3h30 inside, then lunch outside
    c.welcome("E1", "Akash", ts(*TUE, 14))
    said = c.goodbye("E1", "Akash", ts(*TUE, 17, 30))   # +3h30 = 7h total, NOT 8h
    assert "7 hours" in said and "8 hours" not in said and "Akash" in said


def test_no_hours_when_arrival_was_not_seen():
    c = comp()
    said = c.goodbye("E1", "Akash", ts(*TUE, 17))
    assert "hour" not in said and "minutes" not in said


def test_long_and_short_days():
    c = comp()
    c.welcome("E1", None, ts(*TUE, 8, 30))
    said = c.goodbye("E1", None, ts(*TUE, 19, 0))          # 10.5 h inside
    assert "10 hours 30 minutes" in said and any(w in said.lower() for w in ("rest", "long day"))
    c2 = comp()
    c2.welcome("E2", "Ravi", ts(*TUE, 10))
    said = c2.goodbye("E2", "Ravi", ts(*TUE, 10, 10))
    assert "minutes" not in said and "hour" not in said      # 10 min: no hours quoted


def test_lateness_is_never_mentioned():
    c = comp()
    for h in (10, 11, 12, 14):
        for i in range(6):
            line = c.welcome(f"E{h}{i}", "Akash", ts(*TUE, h)).lower()
            assert "late" not in line


def test_same_person_never_hears_same_line_twice_in_a_row():
    c = comp()
    last = None
    for i in range(40):
        c.goodbye("E1", "Akash", ts(*TUE, 17, i % 50))
        c._people.pop("E1", None)
        line = c._last["E1|plain"]
        assert line != last
        last = line


def test_variety_across_visits():
    c = comp()
    seen = {c.welcome("E1", "Akash", ts(*TUE, 9, i)) for i in range(1)}
    seen |= {c.welcome(f"X{i}", "Akash", ts(*TUE, 10)) for i in range(12)}
    assert len(seen) >= 3


def test_return_after_break_says_welcome_back():
    c = comp()
    c.welcome("E1", "Akash", ts(*TUE, 9))
    c.goodbye("E1", "Akash", ts(*TUE, 13))
    assert c.welcome("E1", "Akash", ts(*TUE, 14)) in [l.format(who=", Akash") for l in st.BACK_IN]


def test_duplicate_in_does_not_restart_the_clock():
    c = comp()
    c.welcome("E1", "A", ts(*TUE, 9))
    c.welcome("E1", "A", ts(*TUE, 9, 5))
    assert "8 hours" in c.goodbye("E1", "A", ts(*TUE, 17))


def test_new_day_resets_hours():
    c = comp()
    c.welcome("E1", "A", ts(*TUE, 9))
    c.goodbye("E1", "A", ts(*TUE, 17))
    c.welcome("E1", "A", ts(2026, 10, 21, 9))
    said = c.goodbye("E1", "A", ts(2026, 10, 21, 9, 40))
    assert "8 hours" not in said


def test_state_survives_restart(tmp_path):
    p = tmp_path / "state.json"
    c = comp(state_path=p)
    c.welcome("E1", "A", ts(*TUE, 9))
    c2 = comp(state_path=p)            # robot restarted at noon
    assert "hours" in c2.goodbye("E1", "A", ts(*TUE, 17)) and "8 hours" in c2.goodbye("E1", "A", ts(*TUE, 17))


def test_corrupt_state_file_is_ignored(tmp_path):
    p = tmp_path / "state.json"
    p.write_text("{not json")
    comp(state_path=p).welcome("E1", "A", ts(*TUE, 9))


def test_mention_hours_can_be_turned_off():
    c = comp(mention_hours=False)
    c.welcome("E1", "A", ts(*TUE, 9))
    said = c.goodbye("E1", "A", ts(*TUE, 17))
    assert "hour" not in said


def test_friday_weekend_wish_can_appear():
    seen = set()
    for seed in range(30):
        c = Composer("Asia/Kolkata", rng=random.Random(seed))
        c.welcome("E1", "A", ts(*FRI, 9))
        seen.add(c.goodbye("E1", "A", ts(*FRI, 17)))
    assert any("weekend" in s.lower() for s in seen)


def test_no_name_still_reads_well():
    c = comp()
    line = c.welcome("E1", None, ts(*TUE, 9))
    assert ",." not in line and " ," not in line and "None" not in line


def test_every_template_formats():
    for pool in (st.FIRST_IN, st.EARLY_IN, st.MONDAY_IN, st.FRIDAY_IN, st.BACK_IN, st.OUT_PLAIN, st.OUT_HOURS,
                 st.OUT_LONG, st.OUT_SHORT, st.OUT_FRIDAY, st.OUT_EARLY_EXIT):
        for line in pool:
            line.format(who=", Akash", pod="morning", leave="day", dur="2 hours")


def make(tmp_path, composer, clock_t):
    (tmp_path / "e" / "E001").mkdir(parents=True)
    (tmp_path / "e" / "E001" / "meta.json").write_text('{"name": "Akash"}')
    sp = ConsoleSpeaker()
    d = VisitorDialogue(sp, ScriptedListener([]), ListenerConfig(retries=0, pause_after_speaking_s=0), sleep=lambda s: None)
    box = {"t": clock_t}
    g = Greeter(PolicyConfig(), sp, d, NameBook(tmp_path / "e"), VisitorLog(tmp_path / "v.jsonl"),
                clock=lambda: box["t"], composer=composer)
    return g, sp, box


def test_greeter_uses_event_time_for_hours(tmp_path):
    t0 = ts(*TUE, 9)
    g, sp, box = make(tmp_path, comp(), t0)
    ev = lambda d, at, u: {"event_uid": u, "direction": d, "employee_code": "E001", "occurred_at": at, "camera_id": "c"}
    box["t"] = t0 + 1
    assert g.handle(ev("IN", t0, "a")) == "greeted"
    box["t"] = ts(*TUE, 17) + 1
    assert g.handle(ev("OUT", ts(*TUE, 17), "b")) == "goodbye"
    assert "8 hours" in sp.said[-1] and "Akash" in sp.said[-1]


def test_greeter_without_composer_keeps_old_sentence(tmp_path):
    t0 = ts(*TUE, 9)
    g, sp, box = make(tmp_path, None, t0)
    g.handle({"event_uid": "a", "direction": "IN", "employee_code": "E001", "occurred_at": t0, "camera_id": "c"})
    assert sp.said == ["Good morning, Akash. Welcome!"]


def test_config_defaults():
    g = RobotConfig().greetings
    assert g.varied and g.mention_hours
