"""Pure attendance rules: no database, no clock, no I/O. Fully unit-testable.

Input : one employee's IN/OUT events for one office day.
Output: sessions, hours inside, break time, status and per-event anomaly flags.

Rules (see the architecture proposal, section 9):
  * An IN opens a session; the next OUT closes it.
  * IN while already inside   -> the event is flagged "duplicate_in"; the earlier session start is kept.
  * OUT with no open session  -> flagged "out_without_in"; no IN time is invented.
  * Day ends still inside     -> status NEEDS_REVIEW and the open session counts 0 seconds
                                 (we never invent a last exit). Exception: the day that is still
                                 running ("now" is inside it) is IN_PROGRESS and counts up to now.
  * Break time = gaps between a session's end and the next session's start.
  * Overnight mode: a session open at midnight is split there and carried into the next day.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from collections.abc import Hashable

IN, OUT = "IN", "OUT"

STATUS_IN_PROGRESS = "IN_PROGRESS"
STATUS_COMPLETE = "COMPLETE"
STATUS_NEEDS_REVIEW = "NEEDS_REVIEW"

REASON_DUPLICATE_IN = "duplicate_in"
REASON_OUT_WITHOUT_IN = "out_without_in"
REASON_OPEN_AT_DAY_END = "open_session_at_day_end"


@dataclass(frozen=True, slots=True)
class RawEvent:
    event_id: Hashable          # only used to report which event is anomalous
    occurred_at: datetime       # timezone-aware
    event_type: str             # IN | OUT


@dataclass(slots=True)
class Session:
    start: datetime
    end: datetime | None = None
    carried_over: bool = False   # started before this day (overnight mode)


@dataclass(slots=True)
class DaySummary:
    first_entry: datetime | None = None
    last_exit: datetime | None = None
    entries_count: int = 0                      # accepted INs (sessions opened by an event)
    exits_count: int = 0                        # accepted OUTs (sessions closed by an event)
    sessions: list[Session] = field(default_factory=list)
    total_inside_seconds: int = 0
    break_seconds: int = 0
    status: str = STATUS_COMPLETE
    needs_review: bool = False
    review_reasons: list[str] = field(default_factory=list)
    anomalies: dict[Hashable, str] = field(default_factory=dict)   # event_id -> reason
    open_at_end: bool = False                    # still inside at the end of the computed window


def compute_day(
    events: list[RawEvent],
    day_start: datetime,
    day_end: datetime,
    as_of: datetime,
    *,
    carried_in: bool = False,
    overnight: bool = False,
) -> DaySummary:
    """Summarise one employee-day.

    day_start/day_end: office-day bounds (local midnight to next local midnight, aware datetimes).
    as_of            : "now". If it falls inside the day, the day is still running.
    carried_in       : overnight mode only; the person was already inside at day_start.
    """
    for dt in (day_start, day_end, as_of):
        if dt.tzinfo is None:
            raise ValueError("all datetimes must be timezone-aware")

    # sorted() is stable: events with equal timestamps keep the order the caller gave (insertion order)
    in_window = sorted((e for e in events if day_start <= e.occurred_at < day_end),
                       key=lambda e: e.occurred_at)

    day_running = day_start <= as_of < day_end
    window_end = as_of if day_running else day_end

    s = DaySummary()
    current: Session | None = None
    if carried_in and overnight:
        current = Session(start=day_start, carried_over=True)
        s.sessions.append(current)
        s.first_entry = day_start

    for e in in_window:
        if e.event_type == IN:
            if current is not None:
                s.anomalies[e.event_id] = REASON_DUPLICATE_IN
                continue
            current = Session(start=e.occurred_at)
            s.sessions.append(current)
            s.entries_count += 1
            if s.first_entry is None:
                s.first_entry = e.occurred_at
        elif e.event_type == OUT:
            if current is None:
                s.anomalies[e.event_id] = REASON_OUT_WITHOUT_IN
                continue
            current.end = e.occurred_at
            current = None
            s.exits_count += 1
            s.last_exit = e.occurred_at
        else:
            raise ValueError(f"unknown event type: {e.event_type!r}")

    s.open_at_end = current is not None

    # --- hours -----------------------------------------------------------------------------
    total = 0
    for sess in s.sessions:
        if sess.end is not None:
            total += _secs(sess.end - sess.start)
        elif day_running:
            total += max(0, _secs(window_end - sess.start))
        elif overnight:
            total += _secs(day_end - sess.start)      # split at midnight
        # else: unclosed on a finished day -> counts 0, never invented
    s.total_inside_seconds = total

    s.break_seconds = sum(
        max(0, _secs(nxt.start - prev.end)) for prev, nxt in zip(s.sessions, s.sessions[1:])
        if prev.end is not None
    )

    # --- status ----------------------------------------------------------------------------
    reasons = sorted(set(s.anomalies.values()))
    if s.open_at_end and not day_running and not overnight:
        reasons.append(REASON_OPEN_AT_DAY_END)
    s.review_reasons = reasons
    s.needs_review = bool(reasons)
    if s.needs_review:
        s.status = STATUS_NEEDS_REVIEW
    elif s.open_at_end and day_running:
        s.status = STATUS_IN_PROGRESS
    else:
        s.status = STATUS_COMPLETE
    return s


def _secs(delta) -> int:
    return int(delta.total_seconds())


def format_hms(seconds: int) -> str:
    h, rem = divmod(max(0, int(seconds)), 3600)
    return f"{h}h{rem // 60:02d}m"
