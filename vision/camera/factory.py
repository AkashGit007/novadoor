from __future__ import annotations

from vision.config import CameraConfig

from .base import CameraInterface
from .file_camera import FileCamera
from .rtsp import RTSPCamera
from .webcam import WebcamCamera


def create_camera(cfg: CameraConfig) -> CameraInterface:
    if cfg.type == "webcam":
        return WebcamCamera(int(cfg.source), width=cfg.width, height=cfg.height, fps=cfg.fps)
    if cfg.type == "rtsp":
        return RTSPCamera(str(cfg.source))
    if cfg.type == "file":
        return FileCamera(str(cfg.source), loop=False, realtime=True)
    if cfg.type == "raspberry_pi":
        raise NotImplementedError(
            "RaspberryPiCamera (Picamera2) is added in Phase 9; use webcam/rtsp/file for now."
        )
    raise ValueError(f"Unknown camera type: {cfg.type}")