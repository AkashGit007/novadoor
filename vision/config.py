"""Typed configuration loaded from YAML, with .env overrides."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator, model_validator


class CameraConfig(BaseModel):
    id: str = "cam-main"
    type: Literal["webcam", "rtsp", "file", "raspberry_pi"] = "webcam"
    source: int | str = 0
    width: int = Field(default=1280, gt=0)
    height: int = Field(default=720, gt=0)
    fps: int = Field(default=30, gt=0)
    reconnect_delay_s: float = Field(default=2.0, gt=0)
    max_reconnect_attempts: int = Field(default=0, ge=0)

    @field_validator("source", mode="before")
    @classmethod
    def _numeric_source_is_index(cls, v: object) -> object:
        if isinstance(v, str) and v.strip().isdigit():
            return int(v.strip())
        return v


class DetectionConfig(BaseModel):
    backend: Literal["yolo"] = "yolo"
    model_path: str = "models/yolov8n.pt"
    confidence: float = Field(default=0.45, ge=0.0, le=1.0)
    iou: float = Field(default=0.5, ge=0.0, le=1.0)
    image_size: int = Field(default=640, gt=0)
    every_n_frames: int = Field(default=2, ge=1)
    device: str = "cpu"


class TrackingConfig(BaseModel):
    backend: Literal["bytetrack_lite"] = "bytetrack_lite"
    high_conf: float = Field(default=0.45, ge=0.0, le=1.0)    # may start/continue tracks
    low_conf: float = Field(default=0.20, ge=0.0, le=1.0)     # may only rescue existing tracks
    match_iou: float = Field(default=0.30, gt=0.0, le=1.0)    # min IoU to associate
    min_hits: int = Field(default=2, ge=1)                    # detections needed to confirm
    lost_buffer: int = Field(default=30, ge=1)                # frames to remember a lost track
    max_coast_frames: int = Field(default=10, ge=0)           # frames a lost track is still shown
    velocity_damping: float = Field(default=0.9, gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _check_thresholds(self) -> "TrackingConfig":
        if self.low_conf > self.high_conf:
            raise ValueError("low_conf must be <= high_conf")
        return self


class FaceConfig(BaseModel):
    """Face detector + embedder models (OpenCV Zoo: YuNet MIT, SFace Apache-2.0)."""
    detector_backend: Literal["yunet"] = "yunet"
    detector_model_path: str = "models/face_detection_yunet_2023mar.onnx"
    detector_score_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    detector_nms_threshold: float = Field(default=0.3, ge=0.0, le=1.0)
    detector_top_k: int = Field(default=20, ge=1)
    embedder_backend: Literal["sface"] = "sface"
    embedder_model_path: str = "models/face_recognition_sface_2021dec.onnx"
    head_region_fraction: float = Field(default=0.5, gt=0.0, le=1.0)   # top part of person box searched for a face


class QualityConfig(BaseModel):
    """Face quality gate. Values are starting points: enroll_cli prints the metrics so you can tune."""
    min_face_px: int = Field(default=60, ge=1)            # face box width in pixels
    min_detector_score: float = Field(default=0.8, ge=0.0, le=1.0)
    min_sharpness: float = Field(default=30.0, ge=0.0)    # Laplacian variance of the face resized to 96x96
    min_brightness: float = Field(default=50.0, ge=0.0, le=255.0)
    max_brightness: float = Field(default=215.0, ge=0.0, le=255.0)
    max_yaw_ratio: float = Field(default=0.45, ge=0.0)    # |nose offset| / eye distance; ~0 = frontal
    max_roll_deg: float = Field(default=25.0, ge=0.0)


class RecognitionConfig(BaseModel):
    gallery_dir: str = "data/enrollment"
    match_threshold: float = Field(default=0.363, ge=-1.0, le=1.0)   # SFace cosine; CALIBRATE on your staff
    min_margin: float = Field(default=0.05, ge=0.0, le=2.0)          # best minus second-best employee


class IdentityConfig(BaseModel):
    votes_required: int = Field(default=3, ge=1)           # k ...
    vote_window: int = Field(default=5, ge=1)              # ... of the last n recognition votes
    min_attempt_interval_s: float = Field(default=0.25, gt=0.0)    # per track, while unlocked
    unknown_retry_interval_s: float = Field(default=1.0, gt=0.0)   # per track, once judged UNKNOWN
    reverify_interval_s: float = Field(default=3.0, gt=0.0)        # per track, while locked (guards ID swaps)
    unknown_after_votes: int = Field(default=6, ge=1)      # unmatched face votes before showing UNKNOWN
    max_attempts_per_frame: int = Field(default=2, ge=1)   # compute bound (important on a Pi)
    track_ttl_s: float = Field(default=5.0, gt=0.0)        # keep identity of a vanished track this long

    @model_validator(mode="after")
    def _check_votes(self) -> "IdentityConfig":
        if self.votes_required > self.vote_window:
            raise ValueError("votes_required must be <= vote_window")
        return self


class DoorConfig(BaseModel):
    """Door line, in the pixel coordinates of the frame used during calibration (scripts/calibrate_door.py)."""
    p1: tuple[float, float] | None = None
    p2: tuple[float, float] | None = None
    inside_point: tuple[float, float] | None = None          # any floor point on the INSIDE of the door
    calibrated_frame_size: tuple[int, int] | None = None     # (width, height); points are rescaled if the camera differs
    hysteresis_px: float = Field(default=25.0, ge=0.0)       # dead zone around the line
    end_margin_px: float = Field(default=40.0, ge=0.0)       # crossings beyond the segment ends do not count
    track_cooldown_s: float = Field(default=0.5, ge=0.0)     # min time between crossings of ONE track (flap guard)
    employee_cooldown_s: float = Field(default=3.0, ge=0.0)  # duplicate same-direction events per employee
    pending_timeout_s: float = Field(default=6.0, gt=0.0)    # wait this long for identity before logging UNKNOWN
    max_coast_frames: int = Field(default=3, ge=0)           # ignore tracks that are only predicted for longer
    min_track_hits: int = Field(default=3, ge=1)             # detections needed before a track can cross

    @model_validator(mode="after")
    def _check_door(self) -> "DoorConfig":
        pts = (self.p1, self.p2, self.inside_point)
        if any(p is not None for p in pts) and any(p is None for p in pts):
            raise ValueError("door.p1, door.p2 and door.inside_point must all be set together")
        if self.p1 is not None and tuple(self.p1) == tuple(self.p2):
            raise ValueError("door.p1 and door.p2 must differ")
        return self


class AppConfig(BaseModel):
    camera: CameraConfig = CameraConfig()
    detection: DetectionConfig = DetectionConfig()
    tracking: TrackingConfig = TrackingConfig()
    face: FaceConfig = FaceConfig()
    quality: QualityConfig = QualityConfig()
    recognition: RecognitionConfig = RecognitionConfig()
    identity: IdentityConfig = IdentityConfig()
    door: DoorConfig = DoorConfig()


def load_config(path: str | Path | None = None) -> AppConfig:
    """Load config from YAML. CAMERA_URL / CAMERA_ID env vars override the camera section."""
    load_dotenv()
    cfg_path = Path(path or os.getenv("CAMERA_CONFIG_PATH", "config/camera_config.yaml"))
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Config file not found: {cfg_path.resolve()}")

    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    door_file = cfg_path.with_name("door.yaml")
    if "door" not in raw and door_file.is_file():
        raw["door"] = (yaml.safe_load(door_file.read_text(encoding="utf-8")) or {}).get("door", {})
    camera_raw = raw.setdefault("camera", {})
    if url := os.getenv("CAMERA_URL"):
        camera_raw["source"] = url
    if cam_id := os.getenv("CAMERA_ID"):
        camera_raw["id"] = cam_id
    return AppConfig.model_validate(raw)
