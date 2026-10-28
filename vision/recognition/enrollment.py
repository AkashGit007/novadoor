"""Enrollment from recorded media (video file or photo folder), plus helpers shared with the webcam path.

Pure logic: the detector, embedder and quality gate are passed in, so everything is testable without models.
Only embeddings are kept. Photos and video frames are never written to disk.
"""
from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from vision.face.base import FaceDetector, FaceEmbedder
from vision.face.quality import QualityGate

logger = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_SIDE_PX = 1280          # phone photos are downscaled before detection (speed; face size stays ample)
MAX_CANDIDATES = 400        # cap on good faces kept in memory before diverse selection


@dataclass
class Candidate:
    embedding: np.ndarray
    source: str             # file name, or "t=12.4s" for video (never a path to a stored image)
    score: float            # detector confidence, used to prefer clean faces


@dataclass
class ScanStats:
    frames_seen: int = 0
    no_face: int = 0
    multi_face: int = 0
    dominant_used: int = 0    # frames with several faces where the clearly largest one was used
    rejected: Counter = field(default_factory=Counter)   # quality reason -> count
    accepted: int = 0

    def summary(self) -> str:
        parts = [f"frames/photos looked at: {self.frames_seen}", f"usable faces: {self.accepted}",
                 f"no face: {self.no_face}", f"several faces (skipped): {self.multi_face}"]
        if self.dominant_used:
            parts.append(f"used the dominant face in {self.dominant_used} multi-face frame(s)")
        if self.rejected:
            top = ", ".join(f"{k} x{v}" for k, v in self.rejected.most_common(4))
            parts.append(f"quality rejects: {top}")
        return "; ".join(parts)


# ---------------------------------------------------------------- frame sources
def iter_photo_frames(folder: str | Path) -> Iterator[tuple[str, np.ndarray]]:
    import cv2

    root = Path(folder)
    if not root.is_dir():
        raise FileNotFoundError(f"Photo folder not found: {root}")
    for p in sorted(root.iterdir()):
        if p.suffix.lower() not in IMAGE_EXTS or not p.is_file():
            continue
        img = cv2.imread(str(p), cv2.IMREAD_COLOR)     # honours EXIF rotation (phone photos)
        if img is None:
            logger.warning("ENROLL_UNREADABLE_IMAGE file=%s", p.name)
            continue
        yield p.name, downscale(img)


def iter_video_frames(path: str | Path, every_s: float = 0.4,
                      max_frames: int = 1500) -> Iterator[tuple[str, np.ndarray]]:
    import cv2

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Video not found: {p}")
    cap = cv2.VideoCapture(str(p))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video: {p}")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        step = max(1, int(round((fps if fps > 1 else 25.0) * every_s)))
        idx, yielded = 0, 0
        while yielded < max_frames:
            ok = cap.grab()
            if not ok:
                break
            if idx % step == 0:
                ok, frame = cap.retrieve()
                if ok and frame is not None:
                    t = idx / fps if fps > 1 else idx / 25.0
                    yield f"t={t:.1f}s", downscale(frame)
                    yielded += 1
            idx += 1
    finally:
        cap.release()


def downscale(img: np.ndarray, max_side: int = MAX_SIDE_PX) -> np.ndarray:
    import cv2

    h, w = img.shape[:2]
    m = max(h, w)
    if m <= max_side:
        return img
    s = max_side / m
    return cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)


# ---------------------------------------------------------------- scanning
def collect_candidates(frames: Iterator[tuple[str, np.ndarray]], detector: FaceDetector, embedder: FaceEmbedder,
                       quality: QualityGate, *, max_candidates: int = MAX_CANDIDATES, dominant_ratio: float = 0.0,
                       progress: Callable[[ScanStats], None] | None = None) -> tuple[list[Candidate], ScanStats]:
    """Keep every frame whose subject is ONE face that passes the quality gate.

    With several faces, the frame is skipped, unless dominant_ratio > 0 and the largest face has at least that many
    times the area of the second largest (the person standing at the camera vs. small background faces)."""
    stats = ScanStats()
    out: list[Candidate] = []
    for source, image in frames:
        stats.frames_seen += 1
        faces = detector.detect(image)
        face = None
        if not faces:
            stats.no_face += 1
        else:
            face = faces[0]
            if len(faces) > 1:
                ranked = sorted(faces, key=lambda f: f.box.width * f.box.height, reverse=True)
                a1 = ranked[0].box.width * ranked[0].box.height
                a2 = ranked[1].box.width * ranked[1].box.height
                if dominant_ratio > 0 and a1 >= dominant_ratio * max(a2, 1e-6):
                    face = ranked[0]
                    stats.dominant_used += 1
                else:
                    stats.multi_face += 1   # cannot tell who the employee is: skip, never guess
                    face = None
        if face is not None:
            q = quality.check(image, face)
            if not q.ok:
                for r in q.reasons:
                    stats.rejected[r.split(" (")[0]] += 1
            else:
                emb = np.asarray(embedder.embed(image, face), dtype=np.float32).reshape(-1)
                n = float(np.linalg.norm(emb))
                if n > 0:
                    out.append(Candidate(emb / n, source, face.score))
                    stats.accepted += 1
        if progress and stats.frames_seen % 25 == 0:
            progress(stats)
        if len(out) >= max_candidates:
            break
    return out, stats


def select_diverse(candidates: list[Candidate], target: int, min_diff: float = 0.96,
                   existing: np.ndarray | None = None) -> np.ndarray:
    """Greedy farthest-point choice: repeatedly take the candidate least similar to what is already chosen.

    Gives varied poses/lighting instead of 15 near-identical frames. Candidates more similar than `min_diff`
    to a chosen (or already enrolled) sample are skipped. Returns (n<=target, dim)."""
    if not candidates or target <= 0:
        return np.zeros((0, 0), np.float32)
    mat = np.stack([c.embedding for c in candidates])
    chosen: list[int] = []
    ref = existing if existing is not None and len(existing) else None
    # best similarity of each candidate to the reference set so far (-1 = nothing chosen yet)
    best = (mat @ ref.T).max(axis=1) if ref is not None else np.full(len(mat), -1.0, np.float32)
    if ref is None:                                   # start from the cleanest face
        first = int(np.argmax([c.score for c in candidates]))
        chosen.append(first)
        best = np.maximum(best, mat @ mat[first])
    while len(chosen) < target:
        masked = best.copy()
        masked[chosen] = np.inf
        i = int(np.argmin(masked))
        if not np.isfinite(masked[i]) or masked[i] > min_diff:
            break                                     # everything left is too similar to what we have
        chosen.append(i)
        best = np.maximum(best, mat @ mat[i])
    return mat[chosen] if chosen else np.zeros((0, mat.shape[1]), np.float32)


# ---------------------------------------------------------------- gallery rules
def merge_samples(existing: np.ndarray | None, new: np.ndarray, max_total: int = 50) -> np.ndarray:
    """--append: keep old samples, add new ones; if over the cap keep the most varied subset."""
    if existing is None or len(existing) == 0:
        return new
    both = np.vstack([existing, new]).astype(np.float32)
    if len(both) <= max_total:
        return both
    cands = [Candidate(v, "", 1.0) for v in both]
    return select_diverse(cands, max_total, min_diff=1.01)     # >1: never skip, just spread out


def find_lookalike(gallery, code: str, embeddings: np.ndarray, threshold: float) -> tuple[str, float] | None:
    """Return (other_code, similarity) if the new face is too close to ANOTHER enrolled employee."""
    mean = embeddings.mean(axis=0)
    n = float(np.linalg.norm(mean))
    if n == 0:
        return None
    mean = mean / n
    hits = [(c, float(np.max(gallery.samples(c) @ mean))) for c in gallery.codes() if c != code]
    hits = [(c, s) for c, s in hits if s >= threshold]
    return max(hits, key=lambda x: x[1]) if hits else None
