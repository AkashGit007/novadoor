import cv2
import numpy as np
import pytest

from vision.camera import FileCamera


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "t.avi"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(10):
        w.write(np.full((48, 64, 3), i * 20, np.uint8))
    w.release()
    return str(path)


def test_reads_all_frames_then_exhausts(video):
    cam = FileCamera(video)
    cam.connect()
    frames = []
    while (f := cam.read()) is not None:
        frames.append(f)
    assert len(frames) == 10
    assert cam.exhausted and not cam.is_alive()
    assert frames[1].timestamp - frames[0].timestamp == pytest.approx(0.1, abs=1e-6)
    cam.release()


def test_loop_never_exhausts(video):
    cam = FileCamera(video, loop=True)
    cam.connect()
    assert all(cam.read() is not None for _ in range(25))
    assert not cam.exhausted
    cam.release()


def test_missing_file_raises():
    from vision.camera import CameraError
    with pytest.raises(CameraError):
        FileCamera("does_not_exist.avi").connect()