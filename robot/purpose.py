"""Understand WHY a visitor came, from the words they said. Simple keyword rules: offline, predictable, easy to extend."""
from __future__ import annotations

import re

NONE, INTERVIEW, DELIVERY, SERVICE, MEETING, OTHER = "none", "interview", "delivery", "service", "meeting", "other"

_RULES: list[tuple[str, re.Pattern]] = [
    (NONE, re.compile(
        r"\b(nothing|no reason|no purpose|nope|just (?:roaming|looking|walking|wandering|passing|browsing|checking|curious|here)|"
        r"roaming|wandering|random|don'?t know|do not know|not sure|lost|wrong (?:place|office|building|floor)|by mistake)\b", re.I)),
    (INTERVIEW, re.compile(r"\b(interview|job|hiring|candidate|recruit\w*|vacanc\w*|resume|cv)\b", re.I)),
    (DELIVERY, re.compile(r"\b(deliver\w*|courier|parcel|package|swiggy|zomato|amazon|flipkart|food|lunch)\b", re.I)),
    (SERVICE, re.compile(r"\b(repair\w*|maintenance|install\w*|plumb\w*|electrician|technician|cleaning|fix\w*|service)\b", re.I)),
    (MEETING, re.compile(r"\b(meet\w*|appointment|see|visit\w*|discuss\w*|client|vendor|demo|presentation|call)\b", re.I)),
]
_HOST = re.compile(
    r"\b(?:meet|meeting with|meeting|see|visit|appointment with|call on)\s+(?:(mr|mrs|ms|miss|dr|mister|madam|sir)\.?\s+)?"
    r"([a-z]+(?:\s+[a-z]+)?)", re.I)
_NOT_HOSTS = {"someone", "somebody", "anyone", "anybody", "the", "my", "a", "an", "our", "your", "you", "him", "her", "them", "hr",
              "team", "manager", "boss", "office", "someone from", "for", "to", "about", "regarding", "today", "now", "here",
              "some", "one", "people", "person", "staff", "reception", "friend"}
_TITLES = {"mr": "Mr", "mister": "Mr", "mrs": "Mrs", "ms": "Ms", "miss": "Miss", "dr": "Dr", "madam": "Madam", "sir": "Sir"}
_PLAIN = re.compile(r"\b(?:meet|meeting|see|visit|appointment|call)\b", re.I)


def extract_host(text: str) -> str | None:
    """'I am here to meet mister sharma' -> 'Mr Sharma'. None when no person is named."""
    m = _HOST.search(text)
    if not m:
        return None
    title = _TITLES.get((m.group(1) or "").lower().strip("."), "")
    words = []
    for w in m.group(2).split():
        if w.lower() in _NOT_HOSTS or _PLAIN.fullmatch(w):
            break
        words.append(w.capitalize())
    if not words:
        return None
    return " ".join(([title] if title else []) + words[:2])


def classify_purpose(text: str | None) -> tuple[str, str | None]:
    """Returns (kind, host). kind is one of none | interview | delivery | service | meeting | other."""
    if not text or not text.strip():
        return NONE, None
    for kind, pattern in _RULES:
        if pattern.search(text):
            return kind, (extract_host(text) if kind == MEETING else None)
    return OTHER, None
