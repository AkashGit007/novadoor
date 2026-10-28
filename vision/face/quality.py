"""Quality gate: only faces that pass are allowed to vote on identity or be enrolled."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from vision.config import QualityConfig

from .base import FaceDetection


@dataclass(frozen=True, slots=True)
class QualityResult:
    ok: bool
    reasons: tuple[str, ...] = ()
    metrics: dict[str, float] = field(default_factory=dict)


def yaw_ratio(landmarks: np.ndarray) -> float:
    """|nose offset from eye midpoint| / eye distance. ~0 frontal, grows as the head turns."""
    re, le, nose = landmarks[0], landmarks[1], landmarks[2]
    eye_dist = abs(float(le[0] - re[0]))
    if eye_dist < 1e-6:
        return 9.99
    return abs(float(nose[0]) - float(re[0] + le[0]) / 2) / eye_dist


def roll_degrees(landmarks: np.ndarray) -> float:
    re, le = landmarks[0], landmarks[1]
    return abs(math.degrees(math.atan2(float(le[1] - re[1]), float(le[0] - re[0]))))


class QualityGate:
    def __init__(self, cfg: QualityConfig) -> None:
        self._cfg = cfg

    def check(self, image: np.ndarray, face: FaceDetection) -> QualityResult:
        c = self._cfg
        reasons: list[str] = []
        h, w = image.shape[:2]
        x1, y1, x2, y2 = face.box.as_int()
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)

        metrics: dict[str, float] = {
            "face_px": float(face.box.width), "score": float(face.score),
            "yaw": yaw_ratio(face.landmarks), "roll": roll_degrees(face.landmarks),
            "sharpness": 0.0, "brightness": 0.0,
        }
        if x2 - x1 < 8 or y2 - y1 < 8:
            return QualityResult(False, ("face outside frame",), metrics)

        # Partly outside the frame -> alignment and embedding are unreliable.
        fx1, fy1, fx2, fy2 = face.box.x1, face.box.y1, face.box.x2, face.box.y2
        margin = 0.1 * face.box.width
        if fx1 < -margin or fy1 < -margin or fx2 > w + margin or fy2 > h + margin:
            reasons.append("face cut off by frame edge")

        gray = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (96, 96), interpolation=cv2.INTER_AREA)   # scale-independent metrics
        metrics["sharpness"] = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        metrics["brightness"] = float(gray.mean())

        if metrics["face_px"] < c.min_face_px:
            reasons.append(f"too small ({metrics['face_px']:.0f}px < {c.min_face_px}px)")
        if metrics["score"] < c.min_detector_score:
            reasons.append("low detector confidence")
        if metrics["sharpness"] < c.min_sharpness:
            reasons.append(f"blurry ({metrics['sharpness']:.0f})")
        if metrics["brightness"] < c.min_brightness:
            reasons.append("too dark")
        if metrics["brightness"] > c.max_brightness:
            reasons.append("too bright")
        if metrics["yaw"] > c.max_yaw_ratio:
            reasons.append("head turned")
        if metrics["roll"] > c.max_roll_deg:
            reasons.append("head tilted")
        return QualityResult(not reasons, tuple(reasons), metrics)
