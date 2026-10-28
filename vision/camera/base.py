"""Camera abstraction. The pipeline depends only on this module, never on cv2.VideoCapture."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np


class CameraError(RuntimeError):
    """Raised when a camera cannot be opened."""


@dataclass(frozen=True, slots=True)
class Frame:
    image: np.ndarray   # BGR, HxWx3, uint8
    timestamp: float    # epoch seconds (synthetic for file replay)
    index: int          # increases per successfully read frame


class CameraInterface(ABC):
    @abstractmethod
    def connect(self) -> None:
        """Open the device. Raise CameraError on failure."""

    @abstractmethod
    def read(self) -> Frame | None:
        """Return the next frame, or None if none is available (never raise for a bad frame)."""

    @abstractmethod
    def release(self) -> None:
        """Release resources. Safe to call repeatedly."""

    @abstractmethod
    def is_alive(self) -> bool:
        """True if the camera is connected and delivering frames."""

    @property
    def exhausted(self) -> bool:
        """True when a finite source (video file) has no more frames."""
        return False

    def __enter__(self) -> "CameraInterface":
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()