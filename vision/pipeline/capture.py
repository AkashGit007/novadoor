"""Helpers for scripts/pi_capture.py: judge a camera picture and pick a clip frame rate.

Needs only numpy + OpenCV, so it is unit-tested on any machine.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

MIN_BRIGHTNESS = 50.0       # same limits as QualityConfig (faces below/above this are rejected anyway)
MAX_BRIGHTNESS = 215.0
MIN_CONTRAST = 25.0         # standard deviation of grey levels
MIN_SHARPNESS = 20.0        # Laplacian variance of the picture shrunk to 640 px wide
MAX_BLOWN_FRACTION = 0.15   # share of nearly white pixels (a bright window or sky behind the door)
MAX_BLACK_FRACTION = 0.40   # share of nearly black pixels


@dataclass(frozen=True, slots=True)
class FrameReport:
    width: int
    height: int
    brightness: float
    contrast: float
    sharpness: float
    blown_fraction: float
    black_fraction: float
    problems: tuple[str, ...] = field(default_factory=tuple)

    @property
    def usable(self) -> bool:
        return not self.problems


def assess_frame(image: np.ndarray) -> FrameReport:
    """Measure a BGR picture and list plain-language problems (empty list = usable)."""
    if image is None or image.size == 0:
        raise ValueError("empty image")
    h, w = image.shape[:2]
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    if w > 640:
        grey = cv2.resize(grey, (640, max(1, round(h * 640 / w))), interpolation=cv2.INTER_AREA)
    brightness = float(grey.mean())
    contrast = float(grey.std())
    sharpness = float(cv2.Laplacian(grey, cv2.CV_64F).var())
    blown = float((grey >= 245).mean())
    black = float((grey <= 10).mean())

    problems: list[str] = []
    if brightness < MIN_BRIGHTNESS:
        problems.append("too dark: add light (a lamp facing the door area) or move the camera")
    elif brightness > MAX_BRIGHTNESS:
        problems.append("too bright: reduce light or exposure")
    if contrast < MIN_CONTRAST:
        problems.append("flat picture (lens covered, dirty, or pointing at a blank wall?)")
    if sharpness < MIN_SHARPNESS:
        problems.append("blurry: clean the lens, check focus, hold the camera still")
    if blown > MAX_BLOWN_FRACTION:
        problems.append("strong backlight: a bright window/sky behind the door will make faces dark; "
                        "move the camera or the light")
    if black > MAX_BLACK_FRACTION:
        problems.append("large black areas: the room is too dark in places")
    return FrameReport(w, h, brightness, contrast, sharpness, blown, black, tuple(problems))


def choose_clip_fps(frames_seen: int, seconds: float, cap: float = 15.0, floor: float = 5.0) -> float:
    """Frame rate to write a clip at, from how fast frames really arrived, so playback runs in real time.

    A camera that delivers 9 fps but is written as 15 fps would play back too fast and distort door timing.
    """
    if frames_seen < 2 or seconds <= 0:
        return cap
    return max(floor, min(cap, frames_seen / seconds))
