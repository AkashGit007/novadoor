from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

IN, OUT = "IN", "OUT"


@dataclass(frozen=True, slots=True)
class CrossingEvent:
    """A track changed side of the door line. Identity is NOT known yet."""
    track_id: int
    direction: str            # IN | OUT
    mono_ts: float            # monotonic clock (timeouts)
    wall_ts: float            # epoch seconds (what gets recorded)
    point: tuple[float, float]


@dataclass(frozen=True, slots=True)
class DoorEvent:
    """A finished event: who (or UNKNOWN), which way, when. Phase 5/6 turn this into an API event."""
    event_uid: str
    direction: str
    occurred_at: float                 # epoch seconds of the CROSSING, not of identity resolution
    camera_id: str
    track_id: int
    employee_code: str | None          # None = unknown person
    confidence: float                  # identity similarity (0 for unknown)
    resolved_after_s: float
    reason: str                        # identified | identified_late | unknown_timeout

    @staticmethod
    def new_uid() -> str:
        return str(uuid.uuid4())


class JsonlEventSink:
    """Append-only local event log (a stand-in for the Phase 6 outbox)."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, ev: DoorEvent) -> None:
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(ev)) + "\n")
