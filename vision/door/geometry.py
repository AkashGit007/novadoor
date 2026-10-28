"""Door line geometry. The 'inside' side is defined by a point, never by a direction convention."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from vision.config import DoorConfig

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class DoorLine:
    p1: Point
    p2: Point
    inside: Point
    _sign: float = field(init=False, default=1.0, repr=False)

    def __post_init__(self) -> None:
        if self.length < 1e-6:
            raise ValueError("door line endpoints must differ")
        raw = self._raw(self.inside)
        if abs(raw) < 1.0:
            raise ValueError("inside point must not lie on the door line")
        object.__setattr__(self, "_sign", 1.0 if raw > 0 else -1.0)

    @property
    def length(self) -> float:
        return math.hypot(self.p2[0] - self.p1[0], self.p2[1] - self.p1[1])

    def _unit(self) -> Point:
        L = self.length
        return ((self.p2[0] - self.p1[0]) / L, (self.p2[1] - self.p1[1]) / L)

    def _raw(self, pt: Point) -> float:
        ux, uy = self._unit()
        return (pt[0] - self.p1[0]) * (-uy) + (pt[1] - self.p1[1]) * ux

    def signed_distance(self, pt: Point) -> float:
        """Pixels from the line: positive on the inside, negative outside."""
        return self._sign * self._raw(pt)

    def along(self, pt: Point) -> float:
        """Position of the point's projection along the segment: 0 at p1, length at p2."""
        ux, uy = self._unit()
        return (pt[0] - self.p1[0]) * ux + (pt[1] - self.p1[1]) * uy

    def scaled(self, sx: float, sy: float) -> "DoorLine":
        f = lambda p: (p[0] * sx, p[1] * sy)  # noqa: E731
        return DoorLine(f(self.p1), f(self.p2), f(self.inside))

    @classmethod
    def from_config(cls, cfg: DoorConfig, frame_size: tuple[int, int] | None = None) -> "DoorLine | None":
        """None if the door has not been calibrated yet. Rescales if the frame size differs from calibration."""
        if cfg.p1 is None or cfg.p2 is None or cfg.inside_point is None:
            return None
        line = cls(tuple(cfg.p1), tuple(cfg.p2), tuple(cfg.inside_point))
        if frame_size and cfg.calibrated_frame_size:
            cw, ch = cfg.calibrated_frame_size
            if (cw, ch) != tuple(frame_size):
                line = line.scaled(frame_size[0] / cw, frame_size[1] / ch)
        return line
