import pytest
from pydantic import ValidationError

from vision.config import load_config

YAML = """
camera:
  id: cam-a
  type: webcam
  source: "0"
detection:
  every_n_frames: 3
"""


def test_load_and_numeric_source(tmp_path, monkeypatch):
    monkeypatch.delenv("CAMERA_URL", raising=False)
    monkeypatch.delenv("CAMERA_ID", raising=False)
    p = tmp_path / "c.yaml"
    p.write_text(YAML)
    cfg = load_config(p)
    assert cfg.camera.source == 0
    assert cfg.detection.every_n_frames == 3


def test_env_override(tmp_path, monkeypatch):
    p = tmp_path / "c.yaml"
    p.write_text(YAML)
    monkeypatch.setenv("CAMERA_URL", "rtsp://x/y")
    assert load_config(p).camera.source == "rtsp://x/y"


def test_invalid_type_rejected(tmp_path, monkeypatch):
    monkeypatch.delenv("CAMERA_URL", raising=False)
    p = tmp_path / "c.yaml"
    p.write_text("camera:\n  type: laser\n")
    with pytest.raises(ValidationError):
        load_config(p)


def test_missing_file():
    with pytest.raises(FileNotFoundError):
        load_config("nope.yaml")