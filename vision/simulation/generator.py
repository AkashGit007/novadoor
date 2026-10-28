"""Fake but realistic door events for demos and dashboard development (no camera needed).

Pure and deterministic for a given seed. Simulated events use camera_id "simulator" so they can be told apart
from real ones and purged. Standard library only.
"""
from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

SIM_CAMERA = "simulator"
SIM_PREFIX = "SIM"


@dataclass(frozen=True)
class SimEvent:
    kind: str                 # "event" | "unknown"
    payload: dict             # exactly the JSON the backend's /internal endpoints expect


def _mk(rng: random.Random, code: str, direction: str, when: datetime, conf: float | None = None) -> SimEvent:
    return SimEvent("event", {
        "event_uid": str(uuid.UUID(int=rng.getrandbits(128), version=4)), "employee_code": code,
        "event_type": direction, "occurred_at": when.astimezone(timezone.utc).isoformat(),
        "camera_id": SIM_CAMERA, "track_id": rng.randint(1, 9999),
        "confidence": round(conf if conf is not None else rng.uniform(0.55, 0.85), 3)})


def _unknown(rng: random.Random, when: datetime, direction: str) -> SimEvent:
    return SimEvent("unknown", {
        "event_uid": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
        "occurred_at": when.astimezone(timezone.utc).isoformat(), "camera_id": SIM_CAMERA,
        "direction": direction, "confidence": round(rng.uniform(0.0, 0.3), 3)})


def _at(day: date, minutes: float, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, datetime.min.time(), tzinfo=tz) + timedelta(minutes=minutes)


def generate_events(codes: list[str], start: date, end: date, *, tz: str = "Asia/Kolkata", seed: int = 7,
                    now: datetime | None = None, absent_rate: float = 0.04, missed_out_rate: float = 0.04,
                    duplicate_in_rate: float = 0.03, unknown_per_day: float = 1.5) -> list[SimEvent]:
    """Events for each weekday in [start, end] (inclusive), sorted by time. Nothing is generated after `now`."""
    zone = ZoneInfo(tz)
    rng = random.Random(seed)
    now = (now or datetime.now(timezone.utc)).astimezone(zone)
    out: list[tuple[datetime, SimEvent]] = []
    day = start
    while day <= end:
        if day.weekday() < 5:                                   # Mon-Fri
            for code in codes:
                if rng.random() < absent_rate:
                    continue
                arrive = rng.gauss(9 * 60 + 15, 25)             # ~09:15, spread ~25 min
                arrive = min(max(arrive, 8 * 60), 11 * 60)
                leave = min(max(rng.gauss(18 * 60, 30), 16 * 60 + 30), 20 * 60)
                stamps: list[tuple[str, float]] = [("IN", arrive)]
                if rng.random() < 0.8:                          # lunch break
                    lo = rng.uniform(12 * 60 + 15, 13 * 60 + 30)
                    stamps += [("OUT", lo), ("IN", lo + rng.uniform(25, 65))]
                if rng.random() < 0.25:                         # short break (coffee/call)
                    t = rng.uniform(15 * 60, 16 * 60 + 15)
                    stamps += [("OUT", t), ("IN", t + rng.uniform(5, 20))]
                if rng.random() >= missed_out_rate:             # otherwise: never seen leaving -> needs review
                    stamps.append(("OUT", leave))
                stamps.sort(key=lambda s: s[1])
                for direction, m in stamps:
                    out.append((_at(day, m, zone), _mk(rng, code, direction, _at(day, m, zone))))
                if rng.random() < duplicate_in_rate:            # camera glitch: a second IN a few seconds later
                    t = _at(day, arrive + rng.uniform(0.2, 0.5), zone)
                    out.append((t, _mk(rng, code, "IN", t)))
            n_unknown = int(unknown_per_day) + (1 if rng.random() < unknown_per_day % 1 else 0)
            for _ in range(n_unknown):                          # visitors / delivery people
                t = _at(day, rng.uniform(9 * 60, 17 * 60), zone)
                out.append((t, _unknown(rng, t, rng.choice(["IN", "OUT"]))))
        day += timedelta(days=1)
    out = [(t, e) for t, e in out if t <= now]
    out.sort(key=lambda p: p[0])
    return [e for _, e in out]
