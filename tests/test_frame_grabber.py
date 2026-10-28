import time

import numpy as np

from vision.camera import CameraError, CameraInterface, Frame, FrameGrabber


class FakeCamera(CameraInterface):
    def __init__(self, n, fail_connects=0):
        self.n, self.i, self.connects = n, 0, 0
        self.fail_connects = fail_connects
        self._alive = False

    def connect(self):
        if self.fail_connects > 0:
            self.fail_connects -= 1
            raise CameraError("boom")
        self.connects += 1
        self._alive = True

    def read(self):
        if self.i >= self.n:
            return None
        f = Frame(np.zeros((2, 2, 3), np.uint8), float(self.i), self.i)
        self.i += 1
        return f

    def release(self):
        self._alive = False

    def is_alive(self):
        return self._alive

    @property
    def exhausted(self):
        return self.i >= self.n


def _drain(grabber, timeout=5.0):
    out, deadline = [], time.time() + timeout
    while time.time() < deadline:
        f = grabber.get(timeout=0.2)
        if f is None:
            if grabber.finished:
                break
            continue
        out.append(f.index)
    return out


def test_lossless_delivers_every_frame_in_order():
    g = FrameGrabber(FakeCamera(20), lossless=True)
    g.start()
    assert _drain(g) == list(range(20))
    g.stop()


def test_reconnects_after_failed_connects():
    cam = FakeCamera(3, fail_connects=2)
    g = FrameGrabber(cam, reconnect_delay_s=0.01, max_reconnect_attempts=5, lossless=True)
    g.start()
    assert _drain(g) == [0, 1, 2]
    assert cam.connects == 1
    g.stop()


def test_gives_up_after_max_attempts():
    cam = FakeCamera(3, fail_connects=99)
    g = FrameGrabber(cam, reconnect_delay_s=0.01, max_reconnect_attempts=2)
    g.start()
    assert _drain(g) == []
    assert g.finished
    g.stop()