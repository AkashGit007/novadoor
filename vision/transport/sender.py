"""Background thread that delivers outbox events to the backend over HTTP (standard library only).

Delivery rules:
  * 2xx                       -> delivered, removed from the outbox (the backend is idempotent on event_uid).
  * 400 / 413 / 422           -> the backend will never accept this event: moved to the dead-letter table.
  * network error, 5xx, 408, 429, and also 401 / 403 / 404
                              -> kept and retried with exponential backoff. 401/403/404 mean a wrong key or URL on
                                 OUR side; dead-lettering would throw away good events, so they wait for you to fix it.
  * Oldest first, so the backend sees events in the order they happened.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable

from vision.door.events import DoorEvent

from .outbox import Outbox
from .payload import PATHS, to_payload, visitor_to_payload

logger = logging.getLogger(__name__)

PERMANENT_REJECT = {400, 413, 422}

Poster = Callable[[str, dict], int]     # (url, payload) -> HTTP status; raises OSError on network failure


class EventSender:
    def __init__(self, outbox: Outbox, base_url: str, service_key: str, *, timeout_s: float = 5.0,
                 max_backoff_s: float = 60.0, batch: int = 20, poster: Poster | None = None) -> None:
        self.outbox = outbox
        self._base = base_url.rstrip("/")
        self._key = service_key
        self._timeout = timeout_s
        self._max_backoff = max_backoff_s
        self._batch = batch
        self._post = poster or self._http_post
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.consecutive_failures = 0
        self.delivered = 0

    # ---- public ----------------------------------------------------------------
    def submit(self, ev: DoorEvent) -> None:
        kind, payload = to_payload(ev)
        self.outbox.add(ev.event_uid, kind, payload)
        self._wake.set()

    def submit_visitor(self, rec: dict) -> None:
        """Queue a robot visitor record (same crash-safe outbox and retry rules as door events)."""
        kind, payload = visitor_to_payload(rec)
        self.outbox.add(payload["visit_uid"], kind, payload)
        self._wake.set()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="event-sender", daemon=True)
        self._thread.start()
        logger.info("Event sender started -> %s (%d event(s) waiting)", self._base, self.outbox.pending_count())

    def stop(self, flush_timeout_s: float = 10.0) -> int:
        """Give the sender a chance to empty the outbox, then stop. Returns how many events remain queued."""
        deadline = time.monotonic() + flush_timeout_s
        while self.outbox.pending_count() and time.monotonic() < deadline and self.consecutive_failures == 0:
            self._wake.set()
            time.sleep(0.1)
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)
        left = self.outbox.pending_count()
        if left:
            logger.warning("%d event(s) are still queued in the outbox; they are sent next time the worker runs.", left)
        return left

    def send_once(self) -> int:
        """Try one batch. Returns how many events were delivered. Stops at the first network/server failure."""
        sent = 0
        for item in self.outbox.oldest(self._batch):
            try:
                status = self._post(self._base + PATHS[item.kind], item.payload)
            except OSError as exc:                       # connection refused, DNS, timeout...
                self.outbox.record_failure(item.id, f"network: {exc}")
                self._failed(f"backend unreachable ({exc})")
                return sent
            if 200 <= status < 300:
                self.outbox.delete(item.id)
                self.consecutive_failures = 0
                self.delivered += 1
                sent += 1
            elif status in PERMANENT_REJECT:
                self.outbox.dead_letter(item.id, f"HTTP {status}")
                logger.error("Backend rejected event %s permanently (HTTP %d); moved to dead-letter.", item.uid, status)
            else:
                self.outbox.record_failure(item.id, f"HTTP {status}")
                hint = " (check SERVICE_API_KEY / --backend-url)" if status in (401, 403, 404) else ""
                self._failed(f"backend answered HTTP {status}{hint}")
                return sent
        return sent

    # ---- internals ----------------------------------------------------------------
    def _failed(self, why: str) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures in (1, 5) or self.consecutive_failures % 20 == 0:
            logger.warning("Delivery failed: %s. %d event(s) kept for retry (attempt %d).", why,
                           self.outbox.pending_count(), self.consecutive_failures)

    def _backoff(self) -> float:
        return min(self._max_backoff, 1.0 * 2 ** min(self.consecutive_failures, 10))

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.send_once()
            except Exception:                            # noqa: BLE001 - the thread must never die
                logger.exception("Unexpected error in event sender")
                self.consecutive_failures += 1
            if self.consecutive_failures:
                self._stop.wait(self._backoff())
            elif self.outbox.pending_count() == 0:
                self._wake.wait(timeout=2.0)
                self._wake.clear()

    def _http_post(self, url: str, payload: dict) -> int:
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "X-Service-Key": self._key})
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.status
        except urllib.error.HTTPError as exc:            # the server answered with an error status
            return exc.code
        except urllib.error.URLError as exc:             # could not reach it
            raise OSError(str(exc.reason)) from exc
