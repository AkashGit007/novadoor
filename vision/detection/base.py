"""Detector abstraction: swap YOLO for ONNX/Hailo/RT-DETR without touching the pipeline."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class BoundingBox:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    @property
    def foot_point(self) -> tuple[float, float]:
        """Bottom-center: the point on the floor used for door crossing (Phase 4)."""
        return ((self.x1 + self.x2) / 2, self.y2)

    def as_int(self) -> tuple[int, int, int, int]:
        return (round(self.x1), round(self.y1), round(self.x2), round(self.y2))


@dataclass(frozen=True, slots=True)
class Detection:
    box: BoundingBox
    confidence: float
    label: str = "person"


class PersonDetector(ABC):
    @abstractmethod
    def load(self) -> None:
        """Load model weights and warm up."""

    @abstractmethod
    def detect(self, image: np.ndarray) -> list[Detection]:
        """Detect persons in a BGR image. Must not raise on a bad frame (return [])."""