"""Shared OpenCV VideoCapture implementation."""
from __future__ import annotations

import logging
import time

import cv2

from .base import CameraError, CameraInterface, Frame

logger = logging.getLogger(__name__)


class OpenCVCamera(CameraInterface):
    MAX_CONSECUTIVE_FAILURES = 30

    def __init__(
        self,
        source: int | str,
        *,
        width: int | None = None,
        height: int | None = None,
        fps: int | None = None,
        backend: int | None = None,
    ) -> None:
        self._source = source
        self._width = width
        self._height = height
        self._fps = fps
        self._backend = backend
        self._cap: cv2.VideoCapture | None = None
        self._failures = 0
        self._index = 0

    # --- hooks -------------------------------------------------------
    def _describe_source(self) -> str:
        return str(self._source)

    def _open(self) -> cv2.VideoCapture:
        if self._backend is None:
            return cv2.VideoCapture(self._source)
        return cv2.VideoCapture(self._source, self._backend)

    def _configure(self, cap: cv2.VideoCapture) -> None:
        if self._width:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
        if self._height:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
        if self._fps:
            cap.set(cv2.CAP_PROP_FPS, self._fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # minimize latency where supported

    def _timestamp(self) -> float:
        return time.time()

    # --- interface ---------------------------------------------------
    def connect(self) -> None:
        self.release()
        cap = self._open()
        if not cap.isOpened():
            cap.release()
            raise CameraError(f"Cannot open camera source: {self._describe_source()}")
        self._configure(cap)
        self._cap = cap
        self._failures = 0
        self._index = 0
        logger.info(
            "CAMERA_CONNECTED source=%s resolution=%dx%d",
            self._describe_source(),
            int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )

    def read(self) -> Frame | None:
        if self._cap is None:
            return None
        try:
            ok, image = self._cap.read()
        except cv2.error:
            logger.exception("CAMERA_READ_ERROR")
            ok, image = False, None
        if not ok or image is None or image.size == 0:
            self._failures += 1
            return None
        self._failures = 0
        frame = Frame(image=image, timestamp=self._timestamp(), index=self._index)
        self._index += 1
        return frame

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def is_alive(self) -> bool:
        return (
            self._cap is not None
            and self._cap.isOpened()
            and self._failures < self.MAX_CONSECUTIVE_FAILURES
        )