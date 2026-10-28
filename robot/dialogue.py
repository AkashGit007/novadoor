"""The visitor conversation: ask name, ask purpose, thank, record. Pure logic, testable without audio."""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

from . import phrases
from .purpose import NONE, classify_purpose
from .config import ListenerConfig
from .listener import Listener
from .speaker import Speaker

_NAME_LEAD = re.compile(
    r"^(?:(?:hello|hi|hey|good (?:morning|afternoon|evening))[, ]+)?"
    r"(?:my name is|my name's|the name is|name is|i am|i'm|im|this is|it is|it's|myself|call me|you can call me)\s+", re.I)
_NAME_TAIL = re.compile(r"\s+(?:sir|madam|ma'am|please|here|speaking)$", re.I)
_NAME_WORD = re.compile(r"^[A-Za-z][A-Za-z.'-]{0,29}$")
_PURPOSE_LEAD = re.compile(
    r"^(?:i am|i'm|im|we are|we're|i have|i've)\s+(?:just\s+)?(?:here|visiting|come|came)(?:\s+(?:for|to|about|regarding))?\s+", re.I)
# Greetings, chit-chat and questions are not names ("hiii", "say something", "what is your name")
_NOT_A_NAME = re.compile(
    r"^(?:h+i+|h+e+l+o+|h+e+y+|yes|no|ok|okay|test|testing|thanks|thank|please|sorry|what|why|who|where|when|how|"
    r"can|could|say|tell|do|does|is|are|nothing|nobody|none)\b", re.I)
MAX_NAME_WORDS = 4
MAX_PURPOSE_CHARS = 200


def extract_name(text: str | None) -> str | None:
    """'my name is ravi kumar' -> 'Ravi Kumar'. None when it does not look like a name."""
    if not text:
        return None
    t = _NAME_LEAD.sub("", text.strip().strip(".,!?"))
    t = _NAME_TAIL.sub("", t).strip()
    words = t.split()
    if _NOT_A_NAME.match(t):
        return None
    if not 1 <= len(words) <= MAX_NAME_WORDS or not all(_NAME_WORD.match(w) for w in words):
        return None
    return " ".join(w[:1].upper() + w[1:].lower() if w.islower() or w.isupper() else w for w in words)


def clean_purpose(text: str | None) -> str | None:
    """Keep what the visitor said, minus a leading 'I am here for', capped in length."""
    if not text:
        return None
    t = text.strip().strip(".,!?")
    return (_PURPOSE_LEAD.sub("", t, count=1).strip() or t)[:MAX_PURPOSE_CHARS] or None


@dataclass(frozen=True, slots=True)
class VisitorRecord:
    visit_uid: str
    occurred_at: str            # ISO 8601 with time zone
    name: str | None
    purpose: str | None
    status: str                 # complete | name_only | no_answer
    event_uid: str
    camera_id: str
    purpose_kind: str | None = None     # none | interview | delivery | service | meeting | other
    host: str | None = None             # who they came to meet, when they said it


class VisitorDialogue:
    def __init__(self, speaker: Speaker, listener: Listener, cfg: ListenerConfig, timezone: str = "Asia/Kolkata",
                 sleep: Callable[[float], None] = time.sleep, handoff: str = phrases.DEFAULT_HANDOFF, notify_host: bool = False) -> None:
        self._handoff, self._notify_host = handoff, notify_host
        self._say, self._listener, self._cfg = speaker.say, listener, cfg
        self._tz = ZoneInfo(timezone)
        self._sleep = sleep

    def _ask(self, parse: Callable[[str | None], str | None], retry_prompt: str) -> str | None:
        """Listen for an answer; on silence or nonsense, say the retry prompt and listen again (cfg.retries times)."""
        for attempt in range(1 + self._cfg.retries):
            self._sleep(self._cfg.pause_after_speaking_s)
            value = parse(self._listener.listen(self._cfg.answer_timeout_s))
            if value:
                return value
            if attempt < self._cfg.retries:
                self._say(retry_prompt)
        return None

    def run(self, event_uid: str, camera_id: str) -> VisitorRecord:
        started = datetime.now(self._tz).isoformat(timespec="seconds")
        self._say(phrases.ASK_NAME)
        name = self._ask(extract_name, phrases.ASK_NAME_AGAIN)
        purpose, kind, host = None, None, None
        if name is None:
            self._say(phrases.NO_ANSWER)
            status = "no_answer"
        else:
            self._say(phrases.ask_purpose(name))
            purpose = self._ask(clean_purpose, phrases.ASK_PURPOSE_AGAIN)
            kind, host = classify_purpose(purpose)
            self._say(phrases.closing(name, kind, host, self._handoff, self._notify_host))
            status = "name_only" if purpose is None else "no_purpose" if kind == NONE else "complete"
        return VisitorRecord(str(uuid.uuid4()), started, name, purpose, status, event_uid, camera_id, kind, host)
