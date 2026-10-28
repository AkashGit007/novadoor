"""Per-track identity: votes -> lock, with mutual exclusion between tracks.

Track IDs are temporary. Identity is a vote accumulated over several frames and is never
decided from one match. Two ACTIVE tracks can never hold the same employee at once.
"""
from __future__ import annotations

import logging
from collections import Counter, deque
from collections.abc import Collection
from dataclasses import dataclass
from enum import Enum

from vision.config import IdentityConfig
from vision.recognition.gallery import MatchResult

logger = logging.getLogger(__name__)


class IdentityState(str, Enum):
    PENDING = "pending"    # not enough evidence yet (also: no usable face seen)
    LOCKED = "locked"      # identity confirmed
    UNKNOWN = "unknown"    # faces seen, none matched an employee


@dataclass(frozen=True, slots=True)
class TrackIdentity:
    state: IdentityState
    employee_code: str | None = None
    score: float = 0.0
    votes: int = 0


PENDING_IDENTITY = TrackIdentity(IdentityState.PENDING)


@dataclass(frozen=True, slots=True)
class IdentityEvent:
    kind: str                    # LOCKED | CHANGED | CONFLICT_LOST
    track_id: int
    employee_code: str
    score: float
    other_track_id: int | None = None


class _TrackState:
    __slots__ = ("votes", "locked_code", "locked_score", "last_attempt", "last_seen", "n_votes", "active")

    def __init__(self, window: int, now: float) -> None:
        self.votes: deque[tuple[str | None, float]] = deque(maxlen=window)
        self.locked_code: str | None = None
        self.locked_score = 0.0
        self.last_attempt = float("-inf")
        self.last_seen = now
        self.n_votes = 0
        self.active = True


class IdentityManager:
    def __init__(self, cfg: IdentityConfig) -> None:
        self._cfg = cfg
        self._tracks: dict[int, _TrackState] = {}
        self._holders: dict[str, int] = {}     # employee code -> track id holding the lock

    # --- scheduling -----------------------------------------------------
    def last_attempt(self, track_id: int) -> float:
        st = self._tracks.get(track_id)
        return st.last_attempt if st else float("-inf")

    def should_attempt(self, track_id: int, now: float) -> bool:
        st = self._tracks.get(track_id)
        if st is None:
            return True
        if st.locked_code:
            interval = self._cfg.reverify_interval_s
        elif st.n_votes >= self._cfg.unknown_after_votes:
            interval = self._cfg.unknown_retry_interval_s
        else:
            interval = self._cfg.min_attempt_interval_s
        return now - st.last_attempt >= interval

    def note_attempt(self, track_id: int, now: float) -> None:
        """An attempt happened but produced no usable face (no vote)."""
        self._state(track_id, now).last_attempt = now

    # --- evidence -------------------------------------------------------
    def observe(self, track_id: int, result: MatchResult, now: float) -> list[IdentityEvent]:
        """Record one recognition vote from a quality-checked face."""
        st = self._state(track_id, now)
        st.last_attempt = now
        st.n_votes += 1
        code = result.employee_code if result.accepted else None
        st.votes.append((code, result.score))

        cand = self._candidate(st)
        if cand is None:
            return []
        code, mean = cand
        if st.locked_code == code:
            st.locked_score = mean
            return []

        events: list[IdentityEvent] = []
        holder_id = self._holders.get(code)
        if holder_id is not None and holder_id != track_id:
            other = self._tracks.get(holder_id)
            if other is not None and other.active and other.locked_score >= mean:
                # The other active track keeps the employee; this one is told it lost.
                self._drop_votes_for(st, code)
                events.append(IdentityEvent("CONFLICT_LOST", track_id, code, mean, holder_id))
                logger.warning("IDENTITY_CONFLICT code=%s kept_by=%d lost_by=%d", code, holder_id, track_id)
                return events
            if other is not None:
                self._release(holder_id, other)
                self._drop_votes_for(other, code)
                events.append(IdentityEvent("CONFLICT_LOST", holder_id, code, other.locked_score, track_id))
                logger.warning("IDENTITY_CONFLICT code=%s kept_by=%d lost_by=%d", code, track_id, holder_id)

        previous = st.locked_code
        if previous is not None and self._holders.get(previous) == track_id:
            del self._holders[previous]
        st.locked_code, st.locked_score = code, mean
        self._holders[code] = track_id
        kind = "CHANGED" if previous else "LOCKED"
        events.append(IdentityEvent(kind, track_id, code, mean))
        logger.info("IDENTITY_%s track=%d code=%s score=%.2f", kind, track_id, code, mean)
        return events

    def _candidate(self, st: _TrackState) -> tuple[str, float] | None:
        counts = Counter(c for c, _ in st.votes if c is not None)
        best: tuple[str, float] | None = None
        for code, n in counts.items():
            if n < self._cfg.votes_required:
                continue
            mean = sum(s for c, s in st.votes if c == code) / n
            if best is None or mean > best[1]:
                best = (code, mean)
        return best

    @staticmethod
    def _drop_votes_for(st: _TrackState, code: str) -> None:
        kept = [(None if c == code else c, s) for c, s in st.votes]
        st.votes.clear()
        st.votes.extend(kept)

    def _release(self, track_id: int, st: _TrackState) -> None:
        if st.locked_code and self._holders.get(st.locked_code) == track_id:
            del self._holders[st.locked_code]
        st.locked_code, st.locked_score = None, 0.0

    # --- queries / housekeeping ----------------------------------------
    def get(self, track_id: int) -> TrackIdentity:
        st = self._tracks.get(track_id)
        if st is None:
            return PENDING_IDENTITY
        if st.locked_code:
            return TrackIdentity(IdentityState.LOCKED, st.locked_code, st.locked_score, st.n_votes)
        if st.n_votes >= self._cfg.unknown_after_votes:
            return TrackIdentity(IdentityState.UNKNOWN, None, 0.0, st.n_votes)
        return TrackIdentity(IdentityState.PENDING, None, 0.0, st.n_votes)

    def holder_of(self, code: str) -> int | None:
        return self._holders.get(code)

    def prune(self, active_ids: Collection[int], now: float) -> list[int]:
        """Mark which tracks are visible and forget tracks that vanished more than track_ttl_s ago."""
        active = set(active_ids)
        removed: list[int] = []
        for tid, st in list(self._tracks.items()):
            if tid in active:
                st.active, st.last_seen = True, now
            else:
                st.active = False
                if now - st.last_seen > self._cfg.track_ttl_s:
                    self._release(tid, st)
                    del self._tracks[tid]
                    removed.append(tid)
        return removed

    def _state(self, track_id: int, now: float) -> _TrackState:
        st = self._tracks.get(track_id)
        if st is None:
            st = self._tracks[track_id] = _TrackState(self._cfg.vote_window, now)
        st.active, st.last_seen = True, now
        return st
