import numpy as np

from vision.config import QualityConfig
from vision.detection.base import BoundingBox
from vision.face import FaceDetection, QualityGate
from vision.face.quality import roll_degrees, yaw_ratio

RNG = np.random.default_rng(0)


def make_face(x=100, y=80, size=100, score=0.95, nose_dx=0.0, roll=0.0):
    cx = x + size / 2
    re = np.array([cx - 0.2 * size, y + 0.35 * size])
    le = np.array([cx + 0.2 * size, y + 0.35 * size + roll])
    nose = np.array([cx + nose_dx * 0.4 * size, y + 0.55 * size])
    lm = np.stack([re, le, nose, [cx - 0.15 * size, y + 0.8 * size], [cx + 0.15 * size, y + 0.8 * size]])
    return FaceDetection(BoundingBox(x, y, x + size, y + size), score, lm.astype(np.float32))


def textured(h=300, w=400, level=128, amp=60):
    img = RNG.integers(level - amp, level + amp, (h, w, 1), dtype=np.int32)
    return np.repeat(img, 3, axis=2).clip(0, 255).astype(np.uint8)


def test_good_face_passes():
    q = QualityGate(QualityConfig()).check(textured(), make_face())
    assert q.ok, q.reasons


def test_small_face_rejected():
    q = QualityGate(QualityConfig(min_face_px=60)).check(textured(), make_face(size=40))
    assert not q.ok and any("small" in r for r in q.reasons)


def test_blurry_face_rejected():
    img = np.full((300, 400, 3), 128, np.uint8)       # flat image: zero Laplacian variance
    q = QualityGate(QualityConfig()).check(img, make_face())
    assert not q.ok and any("blurry" in r for r in q.reasons)


def test_dark_and_bright_rejected():
    gate = QualityGate(QualityConfig(min_sharpness=0))
    assert any("dark" in r for r in gate.check(textured(level=15, amp=10), make_face()).reasons)
    assert any("bright" in r for r in gate.check(textured(level=245, amp=10), make_face()).reasons)


def test_turned_head_rejected():
    q = QualityGate(QualityConfig(min_sharpness=0)).check(textured(), make_face(nose_dx=1.0))
    assert not q.ok and any("turned" in r for r in q.reasons)


def test_tilted_head_rejected():
    q = QualityGate(QualityConfig(min_sharpness=0)).check(textured(), make_face(roll=40))
    assert any("tilted" in r for r in q.reasons)


def test_low_detector_score_rejected():
    q = QualityGate(QualityConfig(min_sharpness=0)).check(textured(), make_face(score=0.5))
    assert any("confidence" in r for r in q.reasons)


def test_face_cut_off_by_edge():
    q = QualityGate(QualityConfig(min_sharpness=0)).check(textured(), make_face(x=-60))
    assert not q.ok


def test_pose_helpers():
    f = make_face()
    assert yaw_ratio(f.landmarks) < 0.05 and roll_degrees(f.landmarks) < 1
