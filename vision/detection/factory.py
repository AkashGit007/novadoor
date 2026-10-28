from __future__ import annotations

from vision.config import DetectionConfig

from .base import PersonDetector
from .yolo_detector import YoloPersonDetector


def create_detector(cfg: DetectionConfig) -> PersonDetector:
    if cfg.backend == "yolo":
        return YoloPersonDetector(cfg)
    raise ValueError(f"Unknown detector backend: {cfg.backend}")