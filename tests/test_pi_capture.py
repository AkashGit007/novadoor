import importlib.util
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from vision.pipeline.capture import assess_frame, choose_clip_fps

ROOT = Path(__file__).resolve().parent.parent


def _scene(brightness: int, noise: float = 45.0, size=(480, 640)) -> np.ndarray:
    """Blocky random scene: real-looking edges and contrast around a chosen average brightness."""
    rng = np.random.default_rng(0)
    h, w = size
    blocks = rng.normal(brightness, noise, (h // 16 + 1, w // 16 + 1))
    g = np.clip(cv2.resize(blocks, (w, h), interpolation=cv2.INTER_NEAREST), 0, 255).astype(np.uint8)
    return cv2.cvtColor(g, cv2.COLOR_GRAY2BGR)


def test_normal_picture_is_usable():
    r = assess_frame(_scene(120))
    assert r.usable and (r.width, r.height) == (640, 480)


def test_dark_picture_is_flagged():
    r = assess_frame(_scene(20, noise=8))
    assert not r.usable and any("dark" in p for p in r.problems)


def test_overexposed_picture_is_flagged():
    r = assess_frame(_scene(240, noise=10))
    assert any("bright" in p for p in r.problems)


def test_blank_wall_is_flagged_as_flat():
    r = assess_frame(np.full((480, 640, 3), 120, np.uint8))
    assert any("flat" in p for p in r.problems)


def test_bright_window_backlight_is_flagged():
    img = _scene(110)
    img[:, :260] = 255                      # about 40% of the picture is a blown-out window
    r = assess_frame(img)
    assert any("backlight" in p for p in r.problems)


def test_large_picture_is_handled_and_empty_rejected():
    assert assess_frame(_scene(120, size=(1080, 1920))).width == 1920
    with pytest.raises(ValueError):
        assess_frame(np.zeros((0, 0, 3), np.uint8))


def test_clip_fps_follows_real_camera_speed():
    assert choose_clip_fps(20, 2.0, cap=15) == pytest.approx(10.0)
    assert choose_clip_fps(60, 2.0, cap=15) == 15.0          # fast camera: capped
    assert choose_clip_fps(3, 3.0, cap=15) == 5.0            # very slow camera: floor
    assert choose_clip_fps(0, 0.0, cap=15) == 15.0           # nothing measured: default


@pytest.fixture
def pi_capture():
    spec = importlib.util.spec_from_file_location("pi_capture", ROOT / "scripts" / "pi_capture.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pi_capture"] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "in.mp4"
    w = cv2.VideoWriter(str(p), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 240))
    if not w.isOpened():
        pytest.skip("mp4 writer not available here")
    for i in range(90):
        img = _scene(120, size=(240, 320))
        cv2.circle(img, (20 + i * 3, 120), 15, (255, 255, 255), -1)
        w.write(img)
    w.release()
    return p


def test_snapshot_from_a_video_file(pi_capture, video, tmp_path, capsys, monkeypatch):
    out = tmp_path / "snap.jpg"
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(sys, "argv", ["pi_capture", "--type", "file", "--source", str(video), "--snapshot", str(out)])
    code = pi_capture.main()
    assert out.is_file() and cv2.imread(str(out)).shape[:2] == (240, 320)
    assert code in (0, 2)
    assert "Saved" in capsys.readouterr().out


def test_needs_exactly_one_mode(pi_capture, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["pi_capture"])
    assert pi_capture.main() == 1
    monkeypatch.setattr(sys, "argv", ["pi_capture", "--snapshot", "a.jpg", "--clip", "5"])
    assert pi_capture.main() == 1
