"""ByteTrack-style multi-object tracker with a constant-velocity motion model.

Ideas taken from ByteTrack:
  * two-stage association: high-confidence detections first, then low-confidence ones
    rescue tracks that would otherwise be lost (partial occlusion, motion blur);
  * only high-confidence detections may START a new track;
  * lost tracks are kept for a while so the same ID can be recovered.

Differences from the reference implementation (deliberate, for simplicity/testability):
  * a per-coordinate constant-velocity model instead of a Kalman filter;
  * no appearance (Re-ID) features. After a long occlusion the ID may change, which is
    why identity is resolved by the face layer (Phase 3), never by track ID.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment

from vision.config import TrackingConfig
from vision.detection.base import BoundingBox, Detection

from .base import Track, Tracker

logger = logging.getLogger(__name__)

_DAMP_AFTER = 3  # frames without a detection before velocity starts decaying


def _arr(box: BoundingBox) -> np.ndarray:
    return np.array([box.x1, box.y1, box.x2, box.y2], dtype=np.float64)


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairwise IoU between (N,4) and (M,4) xyxy arrays -> (N,M)."""
    if len(a) == 0 or len(b) == 0:
        return np.zeros((len(a), len(b)))
    ix1 = np.maximum(a[:, None, 0], b[None, :, 0])
    iy1 = np.maximum(a[:, None, 1], b[None, :, 1])
    ix2 = np.minimum(a[:, None, 2], b[None, :, 2])
    iy2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    area_a = np.clip(a[:, 2] - a[:, 0], 0, None) * np.clip(a[:, 3] - a[:, 1], 0, None)
    area_b = np.clip(b[:, 2] - b[:, 0], 0, None) * np.clip(b[:, 3] - b[:, 1], 0, None)
    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)


def associate(
    track_boxes: np.ndarray, det_boxes: np.ndarray, min_iou: float
) -> tuple[list[tuple[int, int]], list[int], list[int]]:
    """Hungarian matching on IoU. Returns (matches, unmatched_track_idx, unmatched_det_idx)."""
    n_t, n_d = len(track_boxes), len(det_boxes)
    if n_t == 0 or n_d == 0:
        return [], list(range(n_t)), list(range(n_d))
    iou = iou_matrix(track_boxes, det_boxes)
    rows, cols = linear_sum_assignment(-iou)
    matches: list[tuple[int, int]] = []
    un_t, un_d = set(range(n_t)), set(range(n_d))
    for r, c in zip(rows, cols):
        if iou[r, c] >= min_iou:
            matches.append((int(r), int(c)))
            un_t.discard(int(r))
            un_d.discard(int(c))
    return matches, sorted(un_t), sorted(un_d)


@dataclass
class _TrackState:
    track_id: int
    box: np.ndarray
    last_obs: np.ndarray
    confidence: float
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(4))
    hits: int = 1
    age: int = 1
    frames_since_update: int = 0
    confirmed: bool = False


class ByteTrackerLite(Tracker):
    def __init__(self, cfg: TrackingConfig) -> None:
        self._cfg = cfg
        self._tracks: list[_TrackState] = []
        self._next_id = 1

    # --- public API ----------------------------------------------------
    def reset(self) -> None:
        self._tracks.clear()
        self._next_id = 1

    def predict(self) -> list[Track]:
        self._advance()
        self._prune()
        return self._output()

    def update(self, detections: Sequence[Detection]) -> list[Track]:
        cfg = self._cfg
        self._advance()

        high = [d for d in detections if d.confidence >= cfg.high_conf]
        low = [d for d in detections if cfg.low_conf <= d.confidence < cfg.high_conf]

        # Stage 1: every track vs high-confidence detections.
        pool = self._tracks
        m1, unmatched_t, unmatched_h = associate(
            np.array([t.box for t in pool]).reshape(-1, 4),
            np.array([_arr(d.box) for d in high]).reshape(-1, 4),
            cfg.match_iou,
        )
        for ti, di in m1:
            self._apply(pool[ti], high[di])

        # Stage 2: leftover tracks vs low-confidence detections (rescue, never create).
        leftover = [pool[i] for i in unmatched_t]
        m2, still_unmatched, _ = associate(
            np.array([t.box for t in leftover]).reshape(-1, 4),
            np.array([_arr(d.box) for d in low]).reshape(-1, 4),
            cfg.match_iou,
        )
        for ti, di in m2:
            self._apply(leftover[ti], low[di])

        # Unmatched tentative tracks are dropped immediately (likely false positives).
        dropped = {id(leftover[i]) for i in still_unmatched if not leftover[i].confirmed}
        self._tracks = [t for t in self._tracks if id(t) not in dropped]

        # New tracks from unmatched high-confidence detections.
        for di in unmatched_h:
            self._spawn(high[di])

        self._prune()
        return self._output()

    # --- internals -----------------------------------------------------
    def _advance(self) -> None:
        """Move every track one frame forward using its velocity."""
        for t in self._tracks:
            t.age += 1
            t.frames_since_update += 1
            t.box = t.box + t.velocity
            if t.frames_since_update > _DAMP_AFTER:
                t.velocity = t.velocity * self._cfg.velocity_damping

    def _apply(self, t: _TrackState, det: Detection) -> None:
        obs = _arr(det.box)
        dt = max(t.frames_since_update, 1)
        v_obs = (obs - t.last_obs) / dt
        t.velocity = v_obs if t.hits == 1 else 0.5 * t.velocity + 0.5 * v_obs
        t.box = obs
        t.last_obs = obs
        t.confidence = det.confidence
        t.hits += 1
        t.frames_since_update = 0
        if t.hits >= self._cfg.min_hits:
            t.confirmed = True

    def _spawn(self, det: Detection) -> None:
        obs = _arr(det.box)
        t = _TrackState(self._next_id, obs.copy(), obs.copy(), det.confidence)
        t.confirmed = t.hits >= self._cfg.min_hits
        self._tracks.append(t)
        self._next_id += 1

    def _prune(self) -> None:
        keep = self._cfg.lost_buffer
        before = len(self._tracks)
        self._tracks = [t for t in self._tracks if t.frames_since_update <= keep]
        if len(self._tracks) < before:
            logger.debug("TRACK_REMOVED count=%d", before - len(self._tracks))

    def _output(self) -> list[Track]:
        out = []
        for t in self._tracks:
            if t.confirmed and t.frames_since_update <= self._cfg.max_coast_frames:
                x1, y1, x2, y2 = (float(v) for v in t.box)
                out.append(Track(t.track_id, BoundingBox(x1, y1, x2, y2),
                                 t.confidence, t.hits, t.age, t.frames_since_update))
        return sorted(out, key=lambda tr: tr.track_id)
