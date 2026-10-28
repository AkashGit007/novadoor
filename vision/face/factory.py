from __future__ import annotations

from vision.config import FaceConfig

from .base import FaceDetector, FaceEmbedder
from .sface import SFaceEmbedder
from .yunet import YuNetFaceDetector


def create_face_detector(cfg: FaceConfig) -> FaceDetector:
    if cfg.detector_backend == "yunet":
        return YuNetFaceDetector(cfg)
    raise ValueError(f"Unknown face detector backend: {cfg.detector_backend}")


def create_face_embedder(cfg: FaceConfig) -> FaceEmbedder:
    if cfg.embedder_backend == "sface":
        return SFaceEmbedder(cfg)
    raise ValueError(f"Unknown face embedder backend: {cfg.embedder_backend}")
