"""Durable queue of events waiting to reach the backend (SQLite file, standard library only).

An event is written here BEFORE any network attempt, so a crash, a power cut or a backend outage loses nothing.
It is deleted only after the backend confirms it. Events the backend permanently rejects go to a dead-letter table
instead of being retried forever (or silently dropped).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class OutboxItem:
    id: int
    uid: str
    kind: str
    payload: dict
    attempts: int


class Outbox:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        if str(path) != ":memory:":
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)   # autocommit
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("PRAGMA synchronous=FULL")      # survive a power cut
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS outbox(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
                    payload TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, last_error TEXT, created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS dead_letter(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT, kind TEXT, payload TEXT, reason TEXT, failed_at REAL);
            """)

    def add(self, uid: str, kind: str, payload: dict) -> bool:
        """Queue an event. Returns False if this uid is already queued."""
        with self._lock:
            cur = self._db.execute("INSERT OR IGNORE INTO outbox(uid, kind, payload, created) VALUES (?,?,?,?)",
                                   (uid, kind, json.dumps(payload), time.time()))
            return cur.rowcount == 1

    def oldest(self, limit: int = 20) -> list[OutboxItem]:
        with self._lock:
            rows = self._db.execute("SELECT id, uid, kind, payload, attempts FROM outbox ORDER BY id LIMIT ?", (limit,)).fetchall()
        return [OutboxItem(r[0], r[1], r[2], json.loads(r[3]), r[4]) for r in rows]

    def delete(self, item_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM outbox WHERE id=?", (item_id,))

    def record_failure(self, item_id: int, error: str) -> None:
        with self._lock:
            self._db.execute("UPDATE outbox SET attempts = attempts + 1, last_error = ? WHERE id = ?", (error[:300], item_id))

    def dead_letter(self, item_id: int, reason: str) -> None:
        with self._lock:
            self._db.execute("BEGIN")
            try:
                self._db.execute("INSERT INTO dead_letter(uid, kind, payload, reason, failed_at) "
                                 "SELECT uid, kind, payload, ?, ? FROM outbox WHERE id=?", (reason[:300], time.time(), item_id))
                self._db.execute("DELETE FROM outbox WHERE id=?", (item_id,))
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def pending_count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    def dead_count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM dead_letter").fetchone()[0]

    def close(self) -> None:
        with self._lock:
            self._db.close()
