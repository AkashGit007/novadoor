import numpy as np
import pytest

from vision.detection.base import BoundingBox
from vision.face.base import FaceDetection
from vision.face.quality import QualityResult
from vision.recognition import EmployeeRecord, Gallery
from vision.recognition.enrollment import (
    Candidate, collect_candidates, find_lookalike, merge_samples, select_diverse)

DIM = 16


def unit(v):
    v = np.asarray(v, np.float32)
    return v / np.linalg.norm(v)


def rand_unit(rng, n=1):
    m = rng.normal(size=(n, DIM)).astype(np.float32)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def face(score=0.9):
    return FaceDetection(BoundingBox(0, 0, 100, 100), score, np.zeros((5, 2), np.float32))


class FakeDetector:
    """Frame value (an int stored in image[0,0,0]) decides how many faces: 0, 1, 2."""
    def detect(self, image):
        return [face() for _ in range(int(image[0, 0, 0]))]


class FakeQuality:
    def __init__(self, bad=()):
        self.bad = set(bad)

    def check(self, image, f):
        v = int(image[0, 0, 1])
        if v in self.bad:
            return QualityResult(False, ("blurry (5)",))
        return QualityResult(True)


class FakeEmbedder:
    def __init__(self, vecs):
        self.vecs = vecs

    def embed(self, image, f):
        return self.vecs[int(image[0, 0, 2])]


def img(faces, qual, idx):
    a = np.zeros((20, 20, 3), np.uint8)
    a[0, 0] = (faces, qual, idx)
    return a


def test_collect_counts_every_kind_of_frame():
    rng = np.random.default_rng(0)
    vecs = rand_unit(rng, 6)
    frames = [("a", img(0, 0, 0)), ("b", img(2, 0, 1)), ("c", img(1, 9, 2)), ("d", img(1, 0, 3)), ("e", img(1, 0, 4))]
    cands, st = collect_candidates(iter(frames), FakeDetector(), FakeEmbedder(vecs), FakeQuality(bad={9}))
    assert (st.frames_seen, st.no_face, st.multi_face, st.accepted) == (5, 1, 1, 2)
    assert st.rejected["blurry"] == 1
    assert [c.source for c in cands] == ["d", "e"]
    assert "usable faces: 2" in st.summary()


def test_multi_face_frames_are_never_used():
    vecs = rand_unit(np.random.default_rng(1), 2)
    cands, st = collect_candidates(iter([("x", img(2, 0, 0))]), FakeDetector(), FakeEmbedder(vecs), FakeQuality())
    assert cands == [] and st.multi_face == 1


def test_select_diverse_skips_near_duplicates_and_respects_target():
    rng = np.random.default_rng(2)
    base = rand_unit(rng, 3)
    cands = [Candidate(base[0], "a", 0.9), Candidate(unit(base[0] + 0.001 * rng.normal(size=DIM)), "a2", 0.8),
             Candidate(base[1], "b", 0.9), Candidate(base[2], "c", 0.9)]
    out = select_diverse(cands, target=10, min_diff=0.96)
    assert len(out) == 3                       # the near-duplicate was dropped
    assert len(select_diverse(cands, target=2)) == 2


def test_select_diverse_avoids_samples_already_enrolled():
    rng = np.random.default_rng(3)
    old = rand_unit(rng, 1)
    cands = [Candidate(old[0], "same", 0.99), Candidate(rand_unit(rng, 1)[0], "new", 0.5)]
    out = select_diverse(cands, target=5, existing=old)
    assert len(out) == 1 and float(out[0] @ old[0]) < 0.96


def test_select_diverse_empty():
    assert len(select_diverse([], 5)) == 0


def test_merge_samples_appends_and_caps():
    rng = np.random.default_rng(4)
    old, new = rand_unit(rng, 8), rand_unit(rng, 8)
    assert merge_samples(None, new).shape == (8, DIM)
    assert merge_samples(old, new, max_total=50).shape == (16, DIM)
    capped = merge_samples(old, new, max_total=10)
    assert capped.shape == (10, DIM)
    assert np.allclose(np.linalg.norm(capped, axis=1), 1.0, atol=1e-5)


def test_find_lookalike_flags_another_employee_only():
    rng = np.random.default_rng(5)
    g = Gallery("fake", DIM)
    a, b = rand_unit(rng, 5), rand_unit(rng, 5)
    g.add_employee(EmployeeRecord("E001", "A"), a)
    g.add_employee(EmployeeRecord("E002", "B"), b)
    assert find_lookalike(g, "E003", a + 0.01, 0.363)[0] == "E001"
    assert find_lookalike(g, "E001", a, 0.363) is None            # own samples are not a clash
    assert find_lookalike(g, "E009", rand_unit(np.random.default_rng(99), 5), 0.9) is None


def test_photo_and_video_iterators(tmp_path):
    cv2 = pytest.importorskip("cv2")
    from vision.recognition.enrollment import downscale, iter_photo_frames, iter_video_frames
    for i in range(3):
        cv2.imwrite(str(tmp_path / f"p{i}.jpg"), np.full((50, 60, 3), 100 + i, np.uint8))
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "broken.jpg").write_bytes(b"not an image")
    names = [n for n, _ in iter_photo_frames(tmp_path)]
    assert names == ["p0.jpg", "p1.jpg", "p2.jpg"]
    with pytest.raises(FileNotFoundError):
        list(iter_photo_frames(tmp_path / "nope"))
    assert downscale(np.zeros((2000, 1000, 3), np.uint8)).shape[:2] == (1280, 640)

    vid = tmp_path / "v.avi"
    w = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for _ in range(50):
        w.write(np.zeros((48, 64, 3), np.uint8))
    w.release()
    frames = list(iter_video_frames(vid, every_s=1.0))
    assert 4 <= len(frames) <= 6 and frames[0][0].startswith("t=")
    with pytest.raises(FileNotFoundError):
        list(iter_video_frames(tmp_path / "missing.mp4"))


# ---------------------------------------------------------------- CLI flow with fake models
def _run_cli(monkeypatch, tmp_path, argv, vecs, frames_spec):
    """Run scripts/enroll_cli.main() with a fake detector/embedder and a temp gallery."""
    import importlib.util
    from pathlib import Path

    from vision.config import AppConfig
    from vision.pipeline.recognition_setup import RecognitionComponents

    spec = importlib.util.spec_from_file_location(
        "enroll_cli", Path(__file__).resolve().parent.parent / "scripts" / "enroll_cli.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    cfg = AppConfig()
    cfg.recognition.gallery_dir = str(tmp_path / "gallery")
    gal = Gallery.load(cfg.recognition.gallery_dir, "fake", DIM)
    comps = RecognitionComponents(FakeDetector(), FakeEmbedder(vecs), gal, FakeQuality())
    monkeypatch.setattr(mod, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(mod, "load_components", lambda c: comps)
    monkeypatch.setattr(mod, "iter_photo_frames", lambda d: iter(frames_spec))
    monkeypatch.setattr("sys.argv", ["enroll_cli.py", *argv])
    return mod.main(), cfg, comps


def test_cli_photos_saves_then_append_adds(monkeypatch, tmp_path):
    rng = np.random.default_rng(10)
    vecs = rand_unit(rng, 20)
    frames = [(f"p{i}", img(1, 0, i)) for i in range(8)]
    rc, cfg, comps = _run_cli(monkeypatch, tmp_path,
                              ["--code", "E010", "--name", "Test P", "--from-photos", "x", "--yes"], vecs, frames)
    assert rc == 0
    g = Gallery.load(cfg.recognition.gallery_dir, "fake", DIM)
    assert len(g.samples("E010")) == 8

    more = [(f"q{i}", img(1, 0, 8 + i)) for i in range(4)]
    rc, cfg, _ = _run_cli(monkeypatch, tmp_path,
                          ["--code", "E010", "--from-photos", "x", "--append", "--yes"], vecs, more)
    assert rc == 0
    g = Gallery.load(cfg.recognition.gallery_dir, "fake", DIM)
    assert len(g.samples("E010")) == 12 and g.record("E010").name == "Test P"


def test_cli_too_few_usable_photos_saves_nothing(monkeypatch, tmp_path, capsys):
    vecs = rand_unit(np.random.default_rng(11), 5)
    frames = [(f"p{i}", img(1, 0, i)) for i in range(3)] + [("multi", img(2, 0, 0))]
    rc, cfg, _ = _run_cli(monkeypatch, tmp_path,
                          ["--code", "E011", "--name", "X", "--from-photos", "x", "--yes"], vecs, frames)
    assert rc == 1 and "need at least 5" in capsys.readouterr().out
    assert not (tmp_path / "gallery" / "E011").exists()


def test_cli_dry_run_writes_nothing(monkeypatch, tmp_path, capsys):
    vecs = rand_unit(np.random.default_rng(12), 8)
    frames = [(f"p{i}", img(1, 0, i)) for i in range(7)]
    rc, cfg, _ = _run_cli(monkeypatch, tmp_path,
                          ["--code", "E012", "--name", "X", "--from-photos", "x", "--dry-run"], vecs, frames)
    assert rc == 0 and "DRY RUN" in capsys.readouterr().out
    assert not (tmp_path / "gallery" / "E012").exists()


def test_cli_refuses_a_face_that_matches_someone_else(monkeypatch, tmp_path, capsys):
    rng = np.random.default_rng(13)
    vecs = rand_unit(rng, 8)
    frames = [(f"p{i}", img(1, 0, i)) for i in range(7)]
    rc, cfg, comps = _run_cli(monkeypatch, tmp_path,
                              ["--code", "E020", "--name", "A", "--from-photos", "x", "--yes"], vecs, frames)
    assert rc == 0
    rc, _, _ = _run_cli(monkeypatch, tmp_path,
                        ["--code", "E021", "--name", "B", "--from-photos", "x", "--yes"], vecs, frames)
    assert rc == 1 and "looks like E020" in capsys.readouterr().out


# ---------------------------------------------------------------- dominant face / missing file
class TwoFaceDetector:
    """Frame marker image[0,0,0]: 1 = one face, 2 = big face + small face, 3 = two similar faces."""
    def detect(self, image):
        k = int(image[0, 0, 0])
        big = FaceDetection(BoundingBox(0, 0, 100, 100), 0.9, np.zeros((5, 2), np.float32))
        small = FaceDetection(BoundingBox(0, 0, 30, 30), 0.9, np.zeros((5, 2), np.float32))
        similar = FaceDetection(BoundingBox(0, 0, 90, 90), 0.9, np.zeros((5, 2), np.float32))
        return {1: [big], 2: [small, big], 3: [big, similar]}[k]


def test_dominant_face_is_used_only_when_clearly_largest():
    vecs = rand_unit(np.random.default_rng(20), 4)
    frames = [("a", img(2, 0, 0)), ("b", img(3, 0, 1)), ("c", img(1, 0, 2))]
    cands, st = collect_candidates(iter(frames), TwoFaceDetector(), FakeEmbedder(vecs), FakeQuality(),
                                   dominant_ratio=2.5)
    assert [c.source for c in cands] == ["a", "c"]
    assert st.dominant_used == 1 and st.multi_face == 1
    cands, st = collect_candidates(iter(frames), TwoFaceDetector(), FakeEmbedder(vecs), FakeQuality(),
                                   dominant_ratio=0.0)
    assert [c.source for c in cands] == ["c"] and st.multi_face == 2


def test_cli_missing_video_prints_error_not_traceback(monkeypatch, tmp_path, capsys):
    vecs = rand_unit(np.random.default_rng(21), 2)
    monkeypatch.setattr("vision.recognition.enrollment.iter_photo_frames", lambda d: iter([]))
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location(
        "enroll_cli2", Path(__file__).resolve().parent.parent / "scripts" / "enroll_cli.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from vision.config import AppConfig
    from vision.pipeline.recognition_setup import RecognitionComponents
    cfg = AppConfig()
    cfg.recognition.gallery_dir = str(tmp_path / "g")
    comps = RecognitionComponents(FakeDetector(), FakeEmbedder(vecs), Gallery("fake", DIM), FakeQuality())
    monkeypatch.setattr(mod, "load_config", lambda p=None: cfg)
    monkeypatch.setattr(mod, "load_components", lambda c: comps)
    monkeypatch.setattr("sys.argv", ["x", "--code", "E1", "--name", "N", "--from-video",
                                     str(tmp_path / "nope.mp4"), "--yes"])
    assert mod.main() == 1
    assert "ERROR: Video not found" in capsys.readouterr().out
