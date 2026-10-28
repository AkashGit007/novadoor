"""In-process fan-out of live events to connected browsers (Server-Sent Events).

publish() is thread-safe (ingestion runs in worker threads); subscribers live on the asyncio loop.
Single-process only. If you ever run several backend workers, replace this with PostgreSQL LISTEN/NOTIFY.
"""
from __future__ import annotations

import asyncio
import threading
from typing import Any


class Broadcaster:
    def __init__(self, queue_size: int = 100) -> None:
        self._subs: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = []
        self._lock = threading.Lock()
        self._queue_size = queue_size

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subs)

    def subscribe(self) -> asyncio.Queue:
        """Call from async code (captures the running loop)."""
        q: asyncio.Queue = asyncio.Queue(maxsize=self._queue_size)
        with self._lock:
            self._subs.append((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs = [s for s in self._subs if s[1] is not q]

    def publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs)
        for loop, q in subs:
            try:
                loop.call_soon_threadsafe(self._offer, q, event)
            except RuntimeError:          # that loop is closed; the client is gone
                self.unsubscribe(q)

    @staticmethod
    def _offer(q: asyncio.Queue, event: dict[str, Any]) -> None:
        if q.full():                      # slow client: drop its oldest message rather than block everyone
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        q.put_nowait(event)
