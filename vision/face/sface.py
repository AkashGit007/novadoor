from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from vision.config import FaceConfig

from .base import FaceDetection, FaceEmbedder, l2_normalize
from .yunet import MODEL_HELP

logger = logging.getLogger(__name__)


class SFaceEmbedder(FaceEmbedder):
    """OpenCV SFace embedder (Apache-2.0, 128-d, cosine similarity)."""

    model_name = "sface_2021dec"
    dim = 128

    def __init__(self, cfg: FaceConfig) -> None:
        self._cfg = cfg
        self._rec = None

    def load(self) -> None:
        import cv2

        if not hasattr(cv2, "FaceRecognizerSF"):
            raise RuntimeError(
                f"This OpenCV build ({cv2.__version__}) has no FaceRecognizerSF. "
                'Try: pip install "opencv-python<5"')
        path = Path(self._cfg.embedder_model_path)
        if not path.is_file():
            raise FileNotFoundError(f"Face embedder model not found: {path.resolve()}\n{MODEL_HELP}")
        self._rec = cv2.FaceRecognizerSF.create(str(path), "")
        logger.info("FACE_EMBEDDER_LOADED model=%s", path.name)

    def embed(self, image: np.ndarray, face: FaceDetection) -> np.ndarray:
        if self._rec is None:
            raise RuntimeError("Face embedder not loaded; call load() first")
        if face.raw is None:
            raise ValueError("SFace needs the detector's raw row (use YuNetFaceDetector)")
        aligned = self._rec.alignCrop(image, face.raw)
        return l2_normalize(self._rec.feature(aligned))
