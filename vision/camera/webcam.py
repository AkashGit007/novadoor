from __future__ import annotations

import sys

import cv2

from .cv_camera import OpenCVCamera


class WebcamCamera(OpenCVCamera):
    """USB/built-in webcam. DirectShow on Windows (fast startup), V4L2 on Linux (Raspberry Pi)."""

    def __init__(self, index: int = 0, *, width: int | None = None,
                 height: int | None = None, fps: int | None = None) -> None:
        if sys.platform == "win32":
            backend = cv2.CAP_DSHOW
        elif sys.platform.startswith("linux"):
            backend = cv2.CAP_V4L2
        else:
            backend = cv2.CAP_ANY
        super().__init__(index, width=width, height=height, fps=fps, backend=backend)

    def _configure(self, cap: cv2.VideoCapture) -> None:
        if sys.platform.startswith("linux"):
            # Ask for MJPG BEFORE the size: most USB webcams only reach 720p/1080p at 30 fps in MJPG;
            # in the default raw format they are limited by USB bandwidth. Cameras without MJPG ignore this.
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        super()._configure(cap)

    def _describe_source(self) -> str:
        return f"webcam:{self._source}"
