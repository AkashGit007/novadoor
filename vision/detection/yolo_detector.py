from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from vision.config import DetectionConfig

from .base import BoundingBox, Detection, PersonDetector

logger = logging.getLogger(__name__)

PERSON_CLASS_ID = 0  # COCO


class YoloPersonDetector(PersonDetector):
    """Ultralytics YOLO person detector.

    NOTE: Ultralytics is AGPL-3.0. Fine for development; decide on licensing before production.
    """

    def __init__(self, cfg: DetectionConfig) -> None:
        self._cfg = cfg
        self._model = None

    def load(self) -> None:
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError('Ultralytics missing. Run: pip install -e ".[yolo]"') from exc

        path = Path(self._cfg.model_path)
        if not path.exists():   # a .pt file, or a folder made by scripts/export_yolo.py (ncnn)
            raise FileNotFoundError(
                f"Model not found: {path.resolve()}\n"
                "Download it: cd models; python -c \"from ultralytics import YOLO; YOLO('yolov8n.pt')\""
            )
        self._model = YOLO(str(path))
        self.detect(np.zeros((self._cfg.image_size, self._cfg.image_size, 3), np.uint8))  # warm-up
        logger.info("DETECTOR_LOADED model=%s device=%s", path.name, self._cfg.device)

    def detect(self, image: np.ndarray) -> list[Detection]:
        if self._model is None:
            raise RuntimeError("Detector not loaded; call load() first")
        if image is None or image.size == 0:
            return []
        try:
            result = self._model.predict(
                image,
                classes=[PERSON_CLASS_ID],
                conf=self._cfg.confidence,
                iou=self._cfg.iou,
                imgsz=self._cfg.image_size,
                device=self._cfg.device,
                verbose=False,
            )[0]
            boxes = result.boxes.xyxy.cpu().numpy()
            scores = result.boxes.conf.cpu().numpy()
        except Exception:
            logger.exception("DETECTOR_ERROR")
            return []
        return [
            Detection(BoundingBox(*map(float, b)), float(s))
            for b, s in zip(boxes, scores, strict=True)
        ]