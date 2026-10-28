"""Threaded frame grabber: latest-frame buffer + automatic reconnect."""
from __future__ import annotations

import logging
import threading

from .base import CameraError, CameraInterface, Frame

logger = logging.getLogger(__name__)


class FrameGrabber:
    """Reads a camera on a background thread.

    lossless=False (live cameras): newest frame overwrites an unread one, so lag never accumulates.
    lossless=True  (video files):  the reader waits for the consumer, so no frame is dropped.
    """

    def __init__(
        self,
        camera: CameraInterface,
        *,
        reconnect_delay_s: float = 2.0,
        max_reconnect_attempts: int = 0,
        lossless: bool = False,
    ) -> None:
        self._camera = camera
        self._delay = reconnect_delay_s
        self._max_attempts = max_reconnect_attempts
        self._lossless = lossless
        self._cond = threading.Condition()
        self._frame: Frame | None = None
        self._stop = threading.Event()
        self._done = False
        self._thread = threading.Thread(target=self._run, name="frame-grabber", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        self._thread.join(timeout=5)
        self._camera.release()

    @property
    def finished(self) -> bool:
        """True once the source is exhausted/given up and every frame was consumed."""
        with self._cond:
            return self._done and self._frame is None

    def get(self, timeout: float = 1.0) -> Frame | None:
        """Return the newest unread frame, or None on timeout."""
        with self._cond:
            if self._frame is None and not self._done:
                self._cond.wait(timeout)
            frame, self._frame = self._frame, None
            self._cond.notify_all()
            return frame

    # --- internals ---------------------------------------------------
    def _run(self) -> None:
        was_alive = False
        try:
            while not self._stop.is_set():
                if self._camera.exhausted:
                    break
                if not self._camera.is_alive():
                    if was_alive:
                        logger.warning("CAMERA_DISCONNECTED")
                        was_alive = False
                    if not self._reconnect():
                        break
                    was_alive = True
                    continue
                was_alive = True
                try:
                    frame = self._camera.read()
                except Exception:  # never let one bad frame kill the thread
                    logger.exception("CAMERA_READ_ERROR")
                    frame = None
                if frame is None:
                    self._stop.wait(0.01)
                    continue
                self._publish(frame)
        finally:
            with self._cond:
                self._done = True
                self._cond.notify_all()

    def _publish(self, frame: Frame) -> None:
        with self._cond:
            if self._lossless:
                while self._frame is not None and not self._stop.is_set():
                    self._cond.wait(0.1)
            self._frame = frame
            self._cond.notify_all()

    def _reconnect(self) -> bool:
        attempt = 0
        delay = self._delay
        while not self._stop.is_set():
            attempt += 1
            if self._max_attempts and attempt > self._max_attempts:
                logger.error("CAMERA_GIVE_UP attempts=%d", attempt - 1)
                return False
            try:
                self._camera.release()
                self._camera.connect()
                return True
            except CameraError as exc:
                logger.warning("CAMERA_RECONNECT_FAILED attempt=%d error=%s", attempt, exc)
            except Exception:
                logger.exception("CAMERA_RECONNECT_ERROR attempt=%d", attempt)
            self._stop.wait(delay)
            delay = min(delay * 2, 30.0)
        return False