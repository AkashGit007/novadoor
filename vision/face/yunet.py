from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from vision.config import FaceConfig
from vision.detection.base import BoundingBox

from .base import FaceDetection, FaceDetector

logger = logging.getLogger(__name__)

MODEL_HELP = "Download the models with: python scripts/download_models.py"


class YuNetFaceDetector(FaceDetector):
    """OpenCV YuNet face detector (MIT licence, ONNX, CPU-friendly)."""

    def __init__(self, cfg: FaceConfig) -> None:
        self._cfg = cfg
        self._det = None
        self._size = (0, 0)

    def load(self) -> None:
        import cv2

        if not hasattr(cv2, "FaceDetectorYN"):
            raise RuntimeError(
                f"This OpenCV build ({cv2.__version__}) has no FaceDetectorYN. "
                'Try: pip install "opencv-python<5"')
        path = Path(self._cfg.detector_model_path)
        if not path.is_file():
            raise FileNotFoundError(f"Face detector model not found: {path.resolve()}\n{MODEL_HELP}")
        self._det = cv2.FaceDetectorYN.create(
            str(path), "", (320, 320), self._cfg.detector_score_threshold,
            self._cfg.detector_nms_threshold, self._cfg.detector_top_k)
        self._size = (320, 320)
        self.detect(np.zeros((240, 320, 3), np.uint8))   # warm-up
        logger.info("FACE_DETECTOR_LOADED model=%s", path.name)

    def detect(self, image: np.ndarray) -> list[FaceDetection]:
        if self._det is None:
            raise RuntimeError("Face detector not loaded; call load() first")
        if image is None or image.size == 0:
            return []
        h, w = image.shape[:2]
        if w < 16 or h < 16:
            return []
        try:
            if (w, h) != self._size:
                self._det.setInputSize((w, h))
                self._size = (w, h)
            _, faces = self._det.detect(image)
        except Exception:
            logger.exception("FACE_DETECTOR_ERROR")
            return []
        if faces is None:
            return []
        out: list[FaceDetection] = []
        for row in faces:
            x, y, bw, bh = (float(v) for v in row[:4])
            out.append(FaceDetection(
                box=BoundingBox(x, y, x + bw, y + bh),
                score=float(row[14]),
                landmarks=np.asarray(row[4:14], dtype=np.float32).reshape(5, 2),
                raw=np.asarray(row, dtype=np.float32).copy(),
            ))
        return out
