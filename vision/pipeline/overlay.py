from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence

import cv2
import numpy as np

from typing import TYPE_CHECKING

from vision.detection.base import Detection
from vision.tracking.base import Track

if TYPE_CHECKING:
    from vision.identity import TrackIdentity


def draw_detections(image: np.ndarray, detections: Sequence[Detection]) -> None:
    for det in detections:
        x1, y1, x2, y2 = det.box.as_int()
        cv2.rectangle(image, (x1, y1), (x2, y2), (0, 200, 0), 2)
        cv2.putText(image, f"{det.label} {det.confidence:.0%}", (x1, max(18, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2, cv2.LINE_AA)


def draw_hud(image: np.ndarray, lines: Sequence[str]) -> None:
    for i, text in enumerate(lines):
        y = 24 + i * 24
        cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4, cv2.LINE_AA)
        cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)


def track_color(track_id: int) -> tuple[int, int, int]:
    """Stable, visually distinct BGR color per track ID."""
    hsv = np.uint8([[[(track_id * 47) % 180, 220, 255]]])
    b, g, r = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)[0, 0]
    return int(b), int(g), int(r)


def draw_tracks(
    image: np.ndarray,
    tracks: Sequence[Track],
    trails: Mapping[int, deque] | None = None,
) -> None:
    """Draw boxes, 'ID n' labels, the foot point and optional movement trails."""
    for t in tracks:
        color = track_color(t.track_id)
        x1, y1, x2, y2 = t.box.as_int()
        occluded = t.frames_since_update > 3   # long coasting = probably hidden
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 1 if occluded else 2)
        label = f"ID {t.track_id}" + (" (lost?)" if occluded else f" {t.confidence:.0%}")
        cv2.putText(image, label, (x1, max(18, y1 - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
        fx, fy = (round(v) for v in t.box.foot_point)
        cv2.circle(image, (fx, fy), 5, color, -1)
        if trails is not None and t.track_id in trails:
            pts = np.array(trails[t.track_id], dtype=np.int32).reshape(-1, 1, 2)
            if len(pts) > 1:
                cv2.polylines(image, [pts], False, color, 2, cv2.LINE_AA)


def draw_identity_tracks(
    image: np.ndarray,
    tracks: Sequence[Track],
    identities: Mapping[int, "TrackIdentity"],
    names: Mapping[str, str] | None = None,
    notes: Mapping[int, str] | None = None,
    trails: Mapping[int, deque] | None = None,
) -> None:
    """Phase 3 overlay: green = identified, orange = still identifying, red = UNKNOWN."""
    from vision.identity import IdentityState   # local import keeps overlay importable without Phase 3 deps

    GREEN, ORANGE, RED = (60, 200, 60), (0, 165, 255), (60, 60, 230)
    for t in tracks:
        ident = identities.get(t.track_id)
        occluded = t.frames_since_update > 3
        if ident is not None and ident.state is IdentityState.LOCKED:
            color = GREEN
            name = (names or {}).get(ident.employee_code or "", ident.employee_code or "?")
            label = f"{name} {ident.score:.2f}"
        elif ident is not None and ident.state is IdentityState.UNKNOWN:
            color, label = RED, "UNKNOWN"
        else:
            color, label = ORANGE, "identifying..."
        x1, y1, x2, y2 = t.box.as_int()
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 1 if occluded else 2)
        text = f"{label}  [track {t.track_id}]"
        cv2.putText(image, text, (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
        if notes and t.track_id in notes and (ident is None or ident.state is not IdentityState.LOCKED):
            cv2.putText(image, notes[t.track_id], (x1, min(image.shape[0] - 6, y2 + 20)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
        fx, fy = (round(v) for v in t.box.foot_point)
        cv2.circle(image, (fx, fy), 5, color, -1)
        if trails is not None and t.track_id in trails:
            pts = np.array(trails[t.track_id], dtype=np.int32).reshape(-1, 1, 2)
            if len(pts) > 1:
                cv2.polylines(image, [pts], False, color, 2, cv2.LINE_AA)


def draw_door(image: np.ndarray, door, hysteresis_px: float, counts: Mapping[str, int] | None = None,
              flash: str | None = None) -> None:
    """Door line (yellow), hysteresis band (thin), an arrow pointing INSIDE, and IN/OUT counters."""
    p1 = tuple(round(v) for v in door.p1)
    p2 = tuple(round(v) for v in door.p2)
    cv2.line(image, p1, p2, (0, 255, 255), 3, cv2.LINE_AA)
    # hysteresis band: the line shifted by +-hysteresis along its normal
    L = door.length
    nx, ny = -(door.p2[1] - door.p1[1]) / L, (door.p2[0] - door.p1[0]) / L
    s = door._sign
    for k in (-1, 1):
        off = (nx * s * k * hysteresis_px, ny * s * k * hysteresis_px)
        a = (round(door.p1[0] + off[0]), round(door.p1[1] + off[1]))
        b = (round(door.p2[0] + off[0]), round(door.p2[1] + off[1]))
        cv2.line(image, a, b, (0, 180, 180), 1, cv2.LINE_AA)
    mid = ((door.p1[0] + door.p2[0]) / 2, (door.p1[1] + door.p2[1]) / 2)
    tip = (round(mid[0] + nx * s * 60), round(mid[1] + ny * s * 60))
    cv2.arrowedLine(image, (round(mid[0]), round(mid[1])), tip, (0, 255, 255), 2, cv2.LINE_AA, tipLength=0.3)
    cv2.putText(image, "INSIDE", (tip[0] + 6, tip[1]), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 1, cv2.LINE_AA)
    lines = []
    if counts is not None:
        lines.append(f"IN {counts.get('IN', 0)}   OUT {counts.get('OUT', 0)}   UNKNOWN {counts.get('UNKNOWN', 0)}")
    if flash:
        lines.append(flash)
    h = image.shape[0]
    for i, text in enumerate(lines):
        y = h - 14 - 28 * (len(lines) - 1 - i)
        cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 5, cv2.LINE_AA)
        cv2.putText(image, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
