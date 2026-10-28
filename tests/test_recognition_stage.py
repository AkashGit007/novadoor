import numpy as np

from vision.config import FaceConfig, IdentityConfig, QualityConfig, RecognitionConfig
from vision.detection.base import BoundingBox
from vision.face import FaceDetection, FaceDetector, FaceEmbedder, QualityGate
from vision.identity import IdentityManager, IdentityState
from vision.pipeline.recognition_stage import RecognitionStage, head_crop, pick_face
from vision.recognition import EmployeeRecord, Gallery
from vision.tracking.base import Track

DIM = 8


def track(tid, x1, y1, x2, y2, since=0):
    return Track(tid, BoundingBox(x1, y1, x2, y2), 0.9, 5, 10, since)


def face_at(cx, cy, size=100, score=0.95):
    lm = np.array([[cx - 20, cy - 10], [cx + 20, cy - 10], [cx, cy + 5], [cx - 15, cy + 25], [cx + 15, cy + 25]], np.float32)
    return FaceDetection(BoundingBox(cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2), score, lm)


class FakeFaceDetector(FaceDetector):
    def __init__(self, faces):
        self.faces, self.calls = faces, 0

    def load(self): ...

    def detect(self, image):
        self.calls += 1
        return list(self.faces)


class FakeEmbedder(FaceEmbedder):
    model_name = "fake"

    def __init__(self, vec):
        self.vec = np.asarray(vec, np.float32)

    def load(self): ...

    def embed(self, image, face):
        return self.vec / np.linalg.norm(self.vec)


def textured(h=600, w=800):
    img = np.random.default_rng(2).integers(60, 200, (h, w, 1), dtype=np.int32)
    return np.repeat(img, 3, axis=2).astype(np.uint8)


def make_stage(faces, vec, enrolled=True, **idkw):
    gal = Gallery("fake", DIM)
    if enrolled:
        gal.add_employee(EmployeeRecord("E1", "Alice"), np.tile(np.eye(DIM)[0], (3, 1)))
    det = FakeFaceDetector(faces)
    idc = IdentityConfig(**idkw)
    stage = RecognitionStage(det, FakeEmbedder(vec), gal, IdentityManager(idc),
                             QualityGate(QualityConfig(min_sharpness=0)), FaceConfig(), RecognitionConfig(), idc)
    return stage, det


def test_head_crop_covers_upper_body_only():
    crop, (x0, y0), head = head_crop(textured(), track(1, 300, 100, 500, 500), 0.5)
    assert y0 <= 100 and crop.shape[0] <= 0.55 * 400 + 25 and x0 < 300
    assert 0 < head[0] < crop.shape[1] and 0 < head[1] < crop.shape[0]


def test_head_crop_rejects_tiny_boxes():
    assert head_crop(textured(), track(1, 10, 10, 15, 15), 0.5) is None


def test_pick_face_prefers_nearest_to_head_and_inside_box():
    near, far = face_at(100, 40), face_at(160, 120)
    assert pick_face([far, near], (100, 40), (50, 150)) is near
    assert pick_face([face_at(300, 40)], (100, 40), (50, 150)) is None     # belongs to someone else


def test_enrolled_person_gets_locked_after_k_votes():
    stage, _ = make_stage([face_at(110, 60)], np.eye(DIM)[0], min_attempt_interval_s=0.1)
    t = track(1, 60, 20, 260, 420)
    img = textured(500, 400)
    for i in range(3):
        ids = stage.process(img, [t], now=i * 0.2)
    assert ids[1].state is IdentityState.LOCKED and ids[1].employee_code == "E1"


def test_stranger_becomes_unknown_never_locked():
    stage, _ = make_stage([face_at(110, 60)], np.eye(DIM)[3], min_attempt_interval_s=0.1, unknown_after_votes=3)
    t = track(1, 60, 20, 260, 420)
    for i in range(4):
        ids = stage.process(textured(500, 400), [t], now=i * 0.2)
    assert ids[1].state is IdentityState.UNKNOWN


def test_no_face_means_pending_not_unknown():
    stage, _ = make_stage([], np.eye(DIM)[0], min_attempt_interval_s=0.1, unknown_after_votes=2)
    t = track(1, 60, 20, 260, 420)
    for i in range(10):
        ids = stage.process(textured(500, 400), [t], now=i * 0.2)
    assert ids[1].state is IdentityState.PENDING
    assert stage.last_quality_note[1] == "no face"


def test_low_quality_face_is_not_a_vote():
    stage, _ = make_stage([face_at(110, 60, size=20)], np.eye(DIM)[0], min_attempt_interval_s=0.1)
    t = track(1, 60, 20, 260, 420)
    for i in range(5):
        ids = stage.process(textured(500, 400), [t], now=i * 0.2)
    assert ids[1].votes == 0 and ids[1].state is IdentityState.PENDING


def test_attempts_are_rate_limited_and_bounded_per_frame():
    stage, det = make_stage([], np.eye(DIM)[0], min_attempt_interval_s=1.0, max_attempts_per_frame=2)
    tracks = [track(i, 20 + 120 * i, 20, 120 + 120 * i, 420) for i in range(4)]
    stage.process(textured(500, 600), tracks, now=0.0)
    assert det.calls == 2                                  # only 2 of 4 tracks served on this frame
    stage.process(textured(500, 600), tracks, now=0.1)
    assert det.calls == 4                                  # the other 2 next frame
    stage.process(textured(500, 600), tracks, now=0.2)
    assert det.calls == 4                                  # all inside their 1 s interval


def test_coasting_tracks_are_skipped():
    stage, det = make_stage([face_at(110, 60)], np.eye(DIM)[0])
    stage.process(textured(500, 400), [track(1, 60, 20, 260, 420, since=2)], now=0.0)
    assert det.calls == 0


def test_empty_gallery_everyone_unknown():
    stage, _ = make_stage([face_at(110, 60)], np.eye(DIM)[0], enrolled=False,
                          min_attempt_interval_s=0.1, unknown_after_votes=2)
    for i in range(3):
        ids = stage.process(textured(500, 400), [track(1, 60, 20, 260, 420)], now=i * 0.2)
    assert ids[1].state is IdentityState.UNKNOWN
