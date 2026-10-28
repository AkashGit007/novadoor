"""Decides what the robot does for each door event."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from . import phrases
from .config import PolicyConfig
from .dialogue import VisitorDialogue, VisitorRecord
from .names import NameBook
from .smalltalk import Composer
from .speaker import Speaker
from .visitors import VisitorLog

logger = logging.getLogger(__name__)


class Greeter:
    def __init__(self, policy: PolicyConfig, speaker: Speaker, dialogue: VisitorDialogue, names: NameBook,
                 visitors: VisitorLog, timezone: str = "Asia/Kolkata",
                 clock: Callable[[], float] = time.time,
                 notify: Callable[[VisitorRecord], None] | None = None,
                 composer: Composer | None = None) -> None:
        self._composer = composer          # None = the old fixed sentences
        self._notify = notify              # e.g. send the visitor to the backend; the local file stays the safety net
        self._p, self._speaker, self._dialogue, self._names, self._visitors = policy, speaker, dialogue, names, visitors
        self._tz = ZoneInfo(timezone)
        self._clock = clock
        self._last_spoken: dict[tuple[str, str], float] = {}
        self._last_visitor = float("-inf")
        self._quiet_until = float("-inf")       # unknown crossings before this belong to the conversation just held

    def _hour(self, now: float) -> int:
        return datetime.fromtimestamp(now, self._tz).hour

    def handle(self, ev: dict) -> str:
        """Act on one door event. Returns what happened (greeted | goodbye | visitor | skip:<why>), for logs and tests."""
        direction = ev.get("direction")
        try:
            occurred = float(ev["occurred_at"])
        except (KeyError, TypeError, ValueError):
            return "skip:bad_event"
        if direction not in ("IN", "OUT"):
            return "skip:bad_event"
        now = self._clock()
        if now - occurred > self._p.max_event_age_s:
            return "skip:stale"

        code = ev.get("employee_code")
        if code:
            return self._known(code, direction, now, occurred)
        return self._unknown(ev, direction, occurred, now)

    def _known(self, code: str, direction: str, now: float, occurred: float | None = None) -> str:
        if direction == "OUT" and not self._p.goodbye:
            return "skip:goodbye_off"
        key = (code, direction)
        if now - self._last_spoken.get(key, float("-inf")) < self._p.greet_cooldown_s:
            return "skip:cooldown"
        self._last_spoken[key] = now
        name = self._names.name_for(code)
        hour = self._hour(now)
        at = occurred if occurred is not None else now      # hours are counted from when people crossed, not when we spoke
        if direction == "IN":
            self._speaker.say(self._composer.welcome(code, name, at) if self._composer else phrases.welcome(name, hour))
            return "greeted"
        self._speaker.say(self._composer.goodbye(code, name, at) if self._composer else phrases.goodbye(name, hour))
        return "goodbye"

    def _unknown(self, ev: dict, direction: str, occurred: float, now: float) -> str:
        if direction != "IN":
            return "skip:unknown_out"          # someone leaving: nothing to ask
        if occurred < self._quiet_until:
            return "skip:same_visitor"         # crossed while we were already talking to a visitor
        if now - self._last_visitor < self._p.visitor_cooldown_s:
            return "skip:visitor_cooldown"
        self._last_visitor = now
        rec = self._dialogue.run(str(ev.get("event_uid", "")), str(ev.get("camera_id", "")))
        self._visitors.append(rec)
        if self._notify is not None:
            try:
                self._notify(rec)
            except Exception:              # noqa: BLE001 - delivery trouble must never stop the robot
                logger.exception("VISITOR_NOTIFY_FAILED visit=%s (it is safe in the local visitor file)", rec.visit_uid)
        self._quiet_until = self._clock()
        self._last_visitor = self._quiet_until
        logger.info("VISITOR status=%s name=%s", rec.status, rec.name)
        return "visitor"
