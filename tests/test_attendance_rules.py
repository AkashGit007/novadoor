from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from backend.app.services.attendance_rules import (
    REASON_DUPLICATE_IN, REASON_OPEN_AT_DAY_END, REASON_OUT_WITHOUT_IN,
    STATUS_COMPLETE, STATUS_IN_PROGRESS, STATUS_NEEDS_REVIEW,
    RawEvent, compute_day, format_hms,
)

IST = ZoneInfo("Asia/Kolkata")
DAY_START = datetime(2026, 10, 15, 0, 0, tzinfo=IST)
DAY_END = DAY_START + timedelta(days=1)
AFTER_DAY = datetime(2026, 10, 16, 9, 0, tzinfo=IST)      # the day is over
MID_DAY = datetime(2026, 10, 15, 14, 0, tzinfo=IST)       # the day is still running


def ev(i, hhmm, typ):
    h, m = map(int, hhmm.split(":"))
    return RawEvent(i, DAY_START.replace(hour=h, minute=m), typ)


def day(events, as_of=AFTER_DAY, **kw):
    return compute_day(events, DAY_START, DAY_END, as_of, **kw)


def test_two_sessions_example_from_proposal():
    s = day([ev(1, "09:12", "IN"), ev(2, "13:04", "OUT"), ev(3, "13:47", "IN"), ev(4, "18:21", "OUT")])
    assert s.total_inside_seconds == 3 * 3600 + 52 * 60 + 4 * 3600 + 34 * 60   # 8h26
    assert format_hms(s.total_inside_seconds) == "8h26m"
    assert s.break_seconds == 43 * 60
    assert (s.entries_count, s.exits_count) == (2, 2)
    assert s.first_entry.hour == 9 and s.first_entry.minute == 12
    assert s.last_exit.hour == 18 and s.last_exit.minute == 21
    assert s.status == STATUS_COMPLETE and not s.needs_review and not s.anomalies


def test_input_order_does_not_matter():
    evs = [ev(4, "18:21", "OUT"), ev(1, "09:12", "IN"), ev(3, "13:47", "IN"), ev(2, "13:04", "OUT")]
    s = day(evs)
    assert s.total_inside_seconds == 8 * 3600 + 26 * 60 and s.break_seconds == 43 * 60


def test_duplicate_in_keeps_earlier_start_and_is_flagged():
    s = day([ev(1, "09:00", "IN"), ev(2, "09:05", "IN"), ev(3, "10:00", "OUT")])
    assert s.anomalies == {2: REASON_DUPLICATE_IN}
    assert s.total_inside_seconds == 3600                 # from 09:00, not 09:05
    assert s.entries_count == 1 and s.needs_review and s.status == STATUS_NEEDS_REVIEW


def test_out_without_in_is_flagged_and_invents_nothing():
    s = day([ev(1, "09:00", "OUT")])
    assert s.anomalies == {1: REASON_OUT_WITHOUT_IN}
    assert s.first_entry is None and s.last_exit is None and s.total_inside_seconds == 0
    assert s.status == STATUS_NEEDS_REVIEW


def test_unclosed_past_day_needs_review_and_counts_zero():
    s = day([ev(1, "09:00", "IN")])
    assert s.open_at_end and s.needs_review and s.status == STATUS_NEEDS_REVIEW
    assert s.review_reasons == [REASON_OPEN_AT_DAY_END]
    assert s.total_inside_seconds == 0 and s.last_exit is None      # nothing fabricated


def test_running_day_counts_up_to_now_and_is_in_progress():
    s = day([ev(1, "09:00", "IN")], as_of=MID_DAY)
    assert s.status == STATUS_IN_PROGRESS and not s.needs_review
    assert s.total_inside_seconds == 5 * 3600


def test_running_day_completed_session_plus_open_session():
    s = day([ev(1, "09:00", "IN"), ev(2, "11:00", "OUT"), ev(3, "12:00", "IN")], as_of=MID_DAY)
    assert s.total_inside_seconds == 2 * 3600 + 2 * 3600
    assert s.break_seconds == 3600 and s.status == STATUS_IN_PROGRESS


def test_no_events_is_empty_complete_day():
    s = day([])
    assert s.total_inside_seconds == 0 and s.first_entry is None and s.status == STATUS_COMPLETE


def test_events_outside_the_day_are_ignored():
    outside = RawEvent(9, DAY_START - timedelta(minutes=1), "IN")
    s = day([outside, ev(1, "09:00", "IN"), ev(2, "10:00", "OUT")])
    assert s.total_inside_seconds == 3600 and not s.anomalies


def test_same_timestamp_keeps_insertion_order():
    s = day([ev(1, "09:00", "IN"), ev(2, "09:00", "OUT")])
    assert s.total_inside_seconds == 0 and not s.anomalies and s.exits_count == 1


def test_overnight_open_session_is_split_at_midnight_without_review():
    s = day([ev(1, "22:00", "IN")], overnight=True)
    assert s.total_inside_seconds == 2 * 3600 and not s.needs_review


def test_overnight_carried_in_session_counts_from_midnight():
    s = day([ev(1, "06:00", "OUT")], carried_in=True, overnight=True)
    assert s.total_inside_seconds == 6 * 3600
    assert s.sessions[0].carried_over and not s.anomalies and s.exits_count == 1


def test_carried_in_ignored_when_overnight_disabled():
    s = day([ev(1, "06:00", "OUT")], carried_in=True, overnight=False)
    assert s.anomalies == {1: REASON_OUT_WITHOUT_IN}


def test_utc_inputs_are_fine():
    utc = timezone.utc
    evs = [RawEvent(1, datetime(2026, 10, 15, 3, 30, tzinfo=utc), "IN"),     # 09:00 IST
           RawEvent(2, datetime(2026, 10, 15, 12, 30, tzinfo=utc), "OUT")]   # 18:00 IST
    s = day(evs)
    assert s.total_inside_seconds == 9 * 3600


def test_naive_datetime_rejected():
    import pytest
    with pytest.raises(ValueError):
        compute_day([], datetime(2026, 1, 1), DAY_END, AFTER_DAY)
