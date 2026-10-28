"""Face abstractions. Detector and embedder are swappable (YuNet/SFace now, InsightFace etc. later)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import numpy as np

from vision.detection.base import BoundingBox


@dataclass(frozen=True, slots=True, eq=False)
class FaceDetection:
    box: BoundingBox
    score: float
    landmarks: np.ndarray            # (5, 2): right eye, left eye, nose, right mouth, left mouth (image coords)
    raw: np.ndarray | None = None    # backend-specific row (YuNet's 15 values) needed by the embedder


class FaceDetector(ABC):
    @abstractmethod
    def load(self) -> None: ...

    @abstractmethod
    def detect(self, image: np.ndarray) -> list[FaceDetection]:
        """Detect faces in a BGR image. Must not raise on a bad frame (return [])."""


class FaceEmbedder(ABC):
    model_name: str = "unknown"

    @abstractmethod
    def load(self) -> None: ...

    @abstractmethod
    def embed(self, image: np.ndarray, face: FaceDetection) -> np.ndarray:
        """Return an L2-normalised float32 vector for the face."""


def l2_normalize(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v
