from __future__ import annotations

from vision.config import TrackingConfig

from .base import Tracker
from .byte_tracker import ByteTrackerLite


def create_tracker(cfg: TrackingConfig) -> Tracker:
    if cfg.backend == "bytetrack_lite":
        return ByteTrackerLite(cfg)
    raise ValueError(f"Unknown tracker backend: {cfg.backend}")
