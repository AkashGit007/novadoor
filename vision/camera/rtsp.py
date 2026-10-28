from __future__ import annotations

import os
import re

import cv2

from .cv_camera import OpenCVCamera


def mask_url(url: str) -> str:
    """Hide credentials in URLs before logging."""
    return re.sub(r"//[^/@]+@", "//***:***@", url)


class RTSPCamera(OpenCVCamera):
    """RTSP/HTTP network stream via FFmpeg, forced to TCP for reliability."""

    def __init__(self, url: str) -> None:
        super().__init__(url, backend=cv2.CAP_FFMPEG)

    def _describe_source(self) -> str:
        return mask_url(str(self._source))

    def _open(self) -> cv2.VideoCapture:
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
        return super()._open()