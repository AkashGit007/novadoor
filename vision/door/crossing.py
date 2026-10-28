"""Door crossing detection: side-of-line + hysteresis + end-margin + flap guard."""
from __future__ import annotations

from collections.abc import Sequence

from vision.config import DoorConfig
from vision.tracking.base import Track

from .events import IN, OUT, CrossingEvent
from .geometry import DoorLine

_FORGET_AFTER_S = 10.0


class _TrackSide:
    __slots__ = ("side", "last_cross", "last_seen")

    def __init__(self, now: float) -> None:
        self.side = 0                  # 0 = not yet confirmed, +1 inside, -1 outside
        self.last_cross = float("-inf")
        self.last_seen = now


class CrossingDetector:
    """A crossing is a CHANGE of confirmed side. Positions inside +-hysteresis never change the side,
    so jitter at the line cannot create events. A track's first confirmed side is its origin (no event)."""

    def __init__(self, door: DoorLine, cfg: DoorConfig) -> None:
        self.door, self._cfg = door, cfg
        self._tracks: dict[int, _TrackSide] = {}

    def update(self, tracks: Sequence[Track], now: float, frame_size: tuple[int, int],
               wall: float | None = None) -> list[CrossingEvent]:
        wall = now if wall is None else wall
        cfg, door = self._cfg, self.door
        fw, fh = frame_size
        events: list[CrossingEvent] = []

        for t in tracks:
            if t.hits < cfg.min_track_hits or t.frames_since_update > cfg.max_coast_frames:
                continue
            st = self._tracks.get(t.track_id)
            if st is None:
                st = self._tracks[t.track_id] = _TrackSide(now)
            st.last_seen = now

            # Feet are on the floor plane; if they are cut off by the bottom edge use the box centre instead.
            pt = t.box.center if t.box.y2 >= fh - 2 else t.box.foot_point
            d = door.signed_distance(pt)
            new_side = 1 if d > cfg.hysteresis_px else -1 if d < -cfg.hysteresis_px else 0
            if new_side == 0:
                continue
            if st.side == 0:
                st.side = new_side                      # origin: no event
                continue
            if new_side == st.side:
                continue

            along = door.along(pt)
            if not (-cfg.end_margin_px <= along <= door.length + cfg.end_margin_px):
                st.side = new_side                      # walked around the end of the line: not a crossing
                continue
            if now - st.last_cross < cfg.track_cooldown_s:
                continue                                # flap guard: keep old side, decide again next frame
            st.side, st.last_cross = new_side, now
            events.append(CrossingEvent(t.track_id, IN if new_side > 0 else OUT, now, wall, pt))

        for tid in [k for k, v in self._tracks.items() if now - v.last_seen > _FORGET_AFTER_S]:
            del self._tracks[tid]
        return events
