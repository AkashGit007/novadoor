"""Tracker abstraction. Track IDs are temporary and are NOT employee IDs."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from vision.detection.base import BoundingBox, Detection


@dataclass(frozen=True, slots=True)
class Track:
    track_id: int
    box: BoundingBox            # current (possibly predicted) position
    confidence: float           # confidence of the last matched detection
    hits: int                   # number of detections matched so far
    age: int                    # frames since the track was created
    frames_since_update: int    # 0 = matched on this frame

    @property
    def is_coasting(self) -> bool:
        """True if the box is a prediction rather than a fresh detection."""
        return self.frames_since_update > 0


class Tracker(ABC):
    @abstractmethod
    def update(self, detections: Sequence[Detection]) -> list[Track]:
        """Advance one frame using fresh detections. Returns confirmed tracks."""

    @abstractmethod
    def predict(self) -> list[Track]:
        """Advance one frame WITHOUT detections (detector skipped). Boxes are extrapolated."""

    @abstractmethod
    def reset(self) -> None:
        """Forget all tracks (e.g. after a camera reconnect)."""
