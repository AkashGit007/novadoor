"""Recognition stage: for tracks that need it, find the face, check quality, embed, match, vote."""
from __future__ import annotations

import logging
from collections.abc import Sequence

import numpy as np

from vision.config import FaceConfig, IdentityConfig, RecognitionConfig
from vision.face.base import FaceDetection, FaceDetector, FaceEmbedder
from vision.face.quality import QualityGate
from vision.identity import IdentityEvent, IdentityManager, TrackIdentity
from vision.recognition.gallery import Gallery, MatchResult
from vision.tracking.base import Track

logger = logging.getLogger(__name__)


def head_crop(image: np.ndarray, track: Track, fraction: float) -> tuple[np.ndarray, tuple[int, int], tuple[float, float]] | None:
    """Crop the upper part of a person box. Returns (crop, (x0, y0), expected head point in crop coords)."""
    h, w = image.shape[:2]
    b = track.box
    bw, bh = b.width, b.height
    if bw < 8 or bh < 8:
        return None
    x0 = max(0, int(b.x1 - 0.15 * bw))
    x1 = min(w, int(b.x2 + 0.15 * bw))
    y0 = max(0, int(b.y1 - 0.05 * bh))
    y1 = min(h, int(b.y1 + fraction * bh))
    if x1 - x0 < 16 or y1 - y0 < 16:
        return None
    head = ((b.x1 + b.x2) / 2 - x0, b.y1 + 0.12 * bh - y0)
    return image[y0:y1, x0:x1], (x0, y0), head


def pick_face(faces: Sequence[FaceDetection], head_point: tuple[float, float], track_x_range: tuple[float, float]) -> FaceDetection | None:
    """The face nearest the expected head position whose centre lies inside the person's width."""
    best, best_d = None, float("inf")
    for f in faces:
        cx, cy = f.box.center
        if not (track_x_range[0] <= cx <= track_x_range[1]):
            continue
        d = (cx - head_point[0]) ** 2 + (cy - head_point[1]) ** 2
        if d < best_d:
            best, best_d = f, d
    return best


class RecognitionStage:
    def __init__(
        self,
        face_detector: FaceDetector,
        embedder: FaceEmbedder,
        gallery: Gallery,
        manager: IdentityManager,
        quality: QualityGate,
        face_cfg: FaceConfig,
        rec_cfg: RecognitionConfig,
        id_cfg: IdentityConfig,
    ) -> None:
        self.face_detector, self.embedder, self.gallery = face_detector, embedder, gallery
        self.manager, self.quality = manager, quality
        self._face_cfg, self._rec_cfg, self._id_cfg = face_cfg, rec_cfg, id_cfg
        self.last_events: list[IdentityEvent] = []
        self.last_quality_note: dict[int, str] = {}   # track id -> why the last face was rejected (debug overlay)
        self.last_votes: list[tuple[int, MatchResult]] = []   # (track id, match) cast during the last process()
        self.attempts_total = 0

    def process(self, image: np.ndarray, tracks: Sequence[Track], now: float) -> dict[int, TrackIdentity]:
        self.last_events = []
        self.last_votes = []
        self.manager.prune([t.track_id for t in tracks], now)
        self.last_quality_note = {k: v for k, v in self.last_quality_note.items() if k in {t.track_id for t in tracks}}

        due = [t for t in tracks if not t.is_coasting and self.manager.should_attempt(t.track_id, now)]
        due.sort(key=lambda t: self.manager.last_attempt(t.track_id))
        for t in due[: self._id_cfg.max_attempts_per_frame]:
            self._attempt(image, t, now)

        return {t.track_id: self.manager.get(t.track_id) for t in tracks}

    def _attempt(self, image: np.ndarray, track: Track, now: float) -> None:
        self.attempts_total += 1
        crop = head_crop(image, track, self._face_cfg.head_region_fraction)
        if crop is None:
            self.manager.note_attempt(track.track_id, now)
            return
        img, (x0, _y0), head = crop
        faces = self.face_detector.detect(img)
        face = pick_face(faces, head, (track.box.x1 - x0, track.box.x2 - x0))
        if face is None:
            self.last_quality_note[track.track_id] = "no face"
            self.manager.note_attempt(track.track_id, now)
            return
        q = self.quality.check(img, face)
        if not q.ok:
            self.last_quality_note[track.track_id] = q.reasons[0]
            self.manager.note_attempt(track.track_id, now)
            return
        self.last_quality_note.pop(track.track_id, None)
        emb = self.embedder.embed(img, face)
        result = self.gallery.match(emb, self._rec_cfg.match_threshold, self._rec_cfg.min_margin)
        self.last_votes.append((track.track_id, result))
        self.last_events += self.manager.observe(track.track_id, result, now)
