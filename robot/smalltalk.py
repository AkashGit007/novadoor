"""Varied, meaningful greetings for employees.

What makes a greeting "meaningful" is real context the robot actually knows:
  * part of the day and weekday,
  * first arrival today vs. coming back after a break,
  * on leaving: how long the person has been in the office today.

Rules kept on purpose:
  * Never mention lateness (a robot announcing "you are late" in front of colleagues is shaming).
  * Hours are "time since I saw you arrive", counting only the time inside (breaks outside are not counted).
    If the robot did not see the arrival (restart, missed event), it does NOT quote hours.
  * Wording is picked from a shuffled bag per person, so the same person never hears the same line twice in a row.
All wording lives here. Change the sentences here only.
"""
from __future__ import annotations

import json
import logging
import os
import random
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- wording
# {name} is filled as ", Akash" style via {who}; {pod} = morning/afternoon/evening; {day} = Monday..Sunday
FIRST_IN = [
    "Good {pod}{who}. Welcome!",
    "Good {pod}{who}. Great to see you.",
    "Hello{who}, good {pod}. Welcome in.",
    "Welcome{who}. Wishing you a productive {pod}.",
    "Good {pod}{who}. Glad you are here.",
    "Hi{who}. Hope your {pod} goes well.",
]
EARLY_IN = [
    "Good {pod}{who}. You are in early today. Nice start!",
    "An early start today{who}. Good {pod}!",
    "Good {pod}{who}. Early bird today, well done.",
]
MONDAY_IN = [
    "Good {pod}{who}. Happy Monday. Let's make it a good week.",
    "Welcome{who}. A fresh week begins, good {pod}.",
]
FRIDAY_IN = [
    "Good {pod}{who}. It is Friday, nearly there!",
    "Welcome{who}. Happy Friday!",
]
BACK_IN = [
    "Welcome back{who}.",
    "Good to see you again{who}.",
    "Welcome back{who}. Hope the break was good.",
    "Back again{who}. Let's carry on.",
]

OUT_PLAIN = [
    "Goodbye{who}. Have a good {leave}.",
    "See you soon{who}. Take care.",
    "Take care{who}. Have a good {leave}.",
    "Bye{who}. See you next time.",
]
OUT_HOURS = [
    "You have been in for {dur} today{who}. Thank you. Have a good {leave}.",
    "That was {dur} in the office today{who}. Well done. Take care.",
    "{dur} today{who}. Thank you for your effort. See you soon.",
    "Goodbye{who}. {dur} in the office today. Have a good {leave}.",
]
OUT_LONG = [
    "That was a long day{who}, {dur} in total. Please get some rest.",
    "{dur} today{who}. Thank you for the hard work. Do rest well.",
]
OUT_SHORT = [
    "Goodbye{who}. Take care, see you soon.",
    "See you next time{who}. Take care.",
]
OUT_FRIDAY = [
    "Goodbye{who}. Enjoy your weekend!",
    "Have a lovely weekend{who}. See you on Monday.",
]
OUT_EARLY_EXIT = [
    "See you later{who}. Take care.",
    "Goodbye{who}. See you soon.",
]


def part_of_day(hour: int) -> str:
    return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"


def duration_words(seconds: float) -> str:
    """'6 hours 20 minutes', '45 minutes'. Rounded to 5 minutes so it sounds natural, never claims false precision."""
    minutes = max(0, int(round(seconds / 60.0 / 5.0)) * 5)
    h, m = divmod(minutes, 60)
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m:
        parts.append(f"{m} minutes")
    return " ".join(parts) or "a few minutes"


class Composer:
    """Chooses what to say. Keeps a small per-person, per-day memory (persisted so a robot restart mid-day does not forget)."""

    def __init__(self, timezone: str = "Asia/Kolkata", *, early_before_hour: int = 8, mention_hours: bool = True,
                 min_hours_to_mention_s: float = 1800.0, long_day_s: float = 9.5 * 3600.0,
                 state_path: str | Path | None = None, rng: random.Random | None = None) -> None:
        self._tz = ZoneInfo(timezone)
        self._early_before, self._mention = early_before_hour, mention_hours
        self._min_s, self._long_s = min_hours_to_mention_s, long_day_s
        self._path = Path(state_path) if state_path else None
        self._rng = rng or random.Random()
        self._date = ""
        self._people: dict[str, dict] = {}     # code -> {"total": seconds inside, "start": epoch|None, "seen_in": bool, "ins": int}
        self._bags: dict[str, list[str]] = {}   # "code|pool" -> remaining lines
        self._last: dict[str, str] = {}
        self._load()

    # ------------------------------------------------------------ state
    def _load(self) -> None:
        if not self._path or not self._path.is_file():
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            self._date, self._people = str(data.get("date", "")), dict(data.get("people", {}))
        except (OSError, ValueError, TypeError):
            logger.warning("GREETER_STATE_UNREADABLE %s: starting fresh", self._path)

    def _save(self) -> None:
        if not self._path:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"date": self._date, "people": self._people}), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError:
            logger.exception("GREETER_STATE_SAVE_FAILED (greetings continue)")

    def _roll_day(self, day: str) -> None:
        if day != self._date:
            self._date, self._people = day, {}
            self._save()

    # ------------------------------------------------------------ picking
    def _pick(self, code: str, pool_name: str, pool: list[str]) -> str:
        key = f"{code}|{pool_name}"
        bag = self._bags.get(key)
        if not bag:
            bag = pool[:]
            self._rng.shuffle(bag)
            if bag and bag[-1] == self._last.get(key) and len(bag) > 1:   # next pop would repeat the previous line
                bag[0], bag[-1] = bag[-1], bag[0]
            self._bags[key] = bag
        line = bag.pop()
        self._last[key] = line
        return line

    # ------------------------------------------------------------ public
    def welcome(self, code: str, name: str | None, at: float) -> str:
        dt = datetime.fromtimestamp(at, self._tz)
        self._roll_day(dt.date().isoformat())
        p = self._people.setdefault(code, {"total": 0.0, "start": None, "seen_in": False, "ins": 0})
        returning = p["ins"] > 0
        if p["start"] is None:          # a duplicate IN while already inside must not restart the clock
            p["start"] = at
        p["seen_in"] = True
        p["ins"] += 1
        self._save()
        if returning:
            pool_name, pool = "back", BACK_IN
        elif dt.hour < self._early_before:
            pool_name, pool = "early", EARLY_IN
        elif dt.weekday() == 0:
            pool_name, pool = "monday", MONDAY_IN
        elif dt.weekday() == 4:
            pool_name, pool = "friday", FRIDAY_IN
        else:
            pool_name, pool = "first", FIRST_IN
        # Monday/Friday/early lines for the first arrival only about half the time, so the plain lines still appear
        if pool_name in ("early", "monday", "friday") and self._rng.random() < 0.4:
            pool_name, pool = "first", FIRST_IN
        return self._pick(code, pool_name, pool).format(who=f", {name}" if name else "", pod=part_of_day(dt.hour))

    def goodbye(self, code: str, name: str | None, at: float) -> str:
        dt = datetime.fromtimestamp(at, self._tz)
        self._roll_day(dt.date().isoformat())
        p = self._people.get(code)
        inside_s = None
        if p and p["start"] is not None and at >= p["start"]:
            p["total"] += at - p["start"]
            p["start"] = None
            inside_s = p["total"]
            self._save()
        elif p and p["start"] is None and p["seen_in"]:
            inside_s = p["total"]          # a second OUT in a row: report the total we already know
        who, leave = (f", {name}" if name else ""), ("evening" if dt.hour >= 17 else "day")
        if dt.weekday() == 4 and dt.hour >= 15 and self._rng.random() < 0.6:
            return self._pick(code, "friday_out", OUT_FRIDAY).format(who=who)
        if inside_s is None or not self._mention:
            pool_name, pool = "plain", OUT_PLAIN        # we did not see the arrival: no hours, never guess
        elif inside_s >= self._long_s:
            pool_name, pool = "long", OUT_LONG
        elif inside_s >= self._min_s:
            pool_name, pool = "hours", OUT_HOURS
        else:
            pool_name, pool = "short", OUT_SHORT
        return self._pick(code, pool_name, pool).format(who=who, leave=leave,
                                                        dur=duration_words(inside_s or 0.0))
