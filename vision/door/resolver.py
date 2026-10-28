"""Turns crossings into finished events by waiting (briefly) for the track's identity."""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vision.config import DoorConfig
from vision.identity import IdentityState, TrackIdentity

from .events import CrossingEvent, DoorEvent

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class _Pending:
    crossing: CrossingEvent
    deadline: float


class PendingResolver:
    """Identity belongs to the TRACK, so a crossing can be resolved before or after the line is crossed:
    - identity locked at crossing time  -> event is emitted immediately
    - not yet                           -> held up to pending_timeout_s while the track is still followed
    - never resolved                    -> emitted as UNKNOWN (employee_code=None)
    Duplicate same-direction events for one employee inside employee_cooldown_s are suppressed
    (survives track-ID switches); unknown events are never suppressed."""

    def __init__(self, cfg: DoorConfig, camera_id: str) -> None:
        self._cfg, self._camera_id = cfg, camera_id
        self._pending: list[_Pending] = []
        self._last_emit: dict[tuple[str, str], float] = {}
        self.suppressed = 0

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def process(self, crossings: Sequence[CrossingEvent], identities: Mapping[int, TrackIdentity],
                now: float) -> list[DoorEvent]:
        for c in crossings:
            self._pending.append(_Pending(c, now + self._cfg.pending_timeout_s))

        out: list[DoorEvent] = []
        still: list[_Pending] = []
        for p in self._pending:
            ident = identities.get(p.crossing.track_id)
            if ident is not None and ident.state is IdentityState.LOCKED and ident.employee_code:
                ev = self._build(p, ident.employee_code, ident.score, now)
                if self._is_duplicate(ev, now):
                    self.suppressed += 1
                    logger.info("EVENT_SUPPRESSED duplicate %s %s", ev.employee_code, ev.direction)
                else:
                    out.append(ev)
            elif now >= p.deadline:
                out.append(self._build(p, None, 0.0, now))
            else:
                still.append(p)
        self._pending = still
        for ev in out:
            if ev.employee_code:
                self._last_emit[(ev.employee_code, ev.direction)] = now
        return out

    def _is_duplicate(self, ev: DoorEvent, now: float) -> bool:
        last = self._last_emit.get((ev.employee_code or "", ev.direction))
        return last is not None and now - last < self._cfg.employee_cooldown_s

    def _build(self, p: _Pending, code: str | None, score: float, now: float) -> DoorEvent:
        waited = now - p.crossing.mono_ts
        reason = ("unknown_timeout" if code is None
                  else "identified" if waited < 1e-6 else "identified_late")
        return DoorEvent(DoorEvent.new_uid(), p.crossing.direction, p.crossing.wall_ts, self._camera_id,
                         p.crossing.track_id, code, score, waited, reason)
