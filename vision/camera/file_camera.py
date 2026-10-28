"""Video file as a camera: deterministic replay for testing the pipeline."""
from __future__ import annotations

import time

import cv2

from .base import Frame
from .cv_camera import OpenCVCamera


class FileCamera(OpenCVCamera):
    def __init__(self, path: str, *, loop: bool = False, realtime: bool = False) -> None:
        super().__init__(path)
        self._loop = loop
        self._realtime = realtime
        self._exhausted = False
        self._video_fps = 25.0
        self._base_time = 0.0
        self._next_due = 0.0

    def _describe_source(self) -> str:
        return f"file:{self._source}"

    def _configure(self, cap: cv2.VideoCapture) -> None:
        fps = cap.get(cv2.CAP_PROP_FPS)
        self._video_fps = fps if fps and fps > 0 else 25.0

    def connect(self) -> None:
        super().connect()
        self._exhausted = False
        self._base_time = time.time()
        self._next_due = time.perf_counter()

    @property
    def exhausted(self) -> bool:
        return self._exhausted

    def read(self) -> Frame | None:
        if self._cap is None or self._exhausted:
            return None
        ok, image = self._cap.read()
        if (not ok or image is None) and self._loop:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, image = self._cap.read()
        if not ok or image is None:
            self._exhausted = True
            return None
        if self._realtime:
            delay = self._next_due - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            self._next_due += 1.0 / self._video_fps
        # Synthetic timestamps make replays reproducible.
        ts = self._base_time + self._index / self._video_fps
        frame = Frame(image=image, timestamp=ts, index=self._index)
        self._index += 1
        return frame

    def is_alive(self) -> bool:
        return self._cap is not None and not self._exhausted