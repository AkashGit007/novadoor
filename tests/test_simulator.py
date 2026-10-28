import json
from datetime import date, datetime, timezone

from contracts.events import MovementEventIn, UnknownEventIn
from vision.simulation import generate_events

CODES = ["SIM001", "SIM002", "SIM003"]
START, END = date(2026, 10, 5), date(2026, 10, 16)       # Mon .. Fri two weeks later
NOW = datetime(2026, 10, 17, 12, 0, tzinfo=timezone.utc)


def test_deterministic_for_a_seed():
    a = generate_events(CODES, START, END, seed=1, now=NOW)
    b = generate_events(CODES, START, END, seed=1, now=NOW)
    c = generate_events(CODES, START, END, seed=2, now=NOW)
    assert a == b and a != c


def test_payloads_satisfy_the_backend_contract():
    for e in generate_events(CODES, START, END, now=NOW):
        model = MovementEventIn if e.kind == "event" else UnknownEventIn
        m = model(**e.payload)
        assert m.camera_id == "simulator"


def test_no_weekends_no_future_and_sorted():
    evs = generate_events(CODES, START, END, now=NOW)
    times = [datetime.fromisoformat(e.payload["occurred_at"]) for e in evs]
    assert times == sorted(times)
    assert all(t <= NOW for t in times)
    from zoneinfo import ZoneInfo
    assert all(t.astimezone(ZoneInfo("Asia/Kolkata")).weekday() < 5 for t in times)


def test_future_events_are_cut_off():
    now = datetime(2026, 10, 12, 4, 0, tzinfo=timezone.utc)      # 09:30 IST Monday
    evs = generate_events(CODES, START, date(2026, 10, 12), now=now)
    assert all(datetime.fromisoformat(e.payload["occurred_at"]) <= now for e in evs)


def test_uids_unique_and_json_serialisable():
    evs = generate_events(CODES, START, END, now=NOW)
    uids = [e.payload["event_uid"] for e in evs]
    assert len(uids) == len(set(uids))
    json.dumps([e.payload for e in evs])


def test_each_person_day_mostly_starts_with_in():
    evs = [e.payload for e in generate_events(CODES, START, END, now=NOW, unknown_per_day=0) if e.kind == "event"]
    first = {}
    for p in evs:
        first.setdefault((p["employee_code"], p["occurred_at"][:10]), p["event_type"])
    assert set(first.values()) == {"IN"}
