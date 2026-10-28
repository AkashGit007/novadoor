"""Load the vision worker's local event log (data/events.jsonl) into the database.

    python scripts/ingest_events.py
    python scripts/ingest_events.py --file data/events.jsonl --db-url postgresql+psycopg://...

Safe to run again and again: every event has a unique id, so repeats are skipped. If events were
stored as "unregistered employee" because the person wasn't in the database yet, add them with
seed_employees.py and run this again; those events are then attributed correctly.
(Phase 6 replaces this file-based step with live HTTP delivery.)
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app.core.config import Settings  # noqa: E402
from backend.app.database.session import make_engine, make_session_factory  # noqa: E402
from backend.app.services.event_service import ingest_movement, ingest_unknown  # noqa: E402
from contracts.events import Direction, MovementEventIn, UnknownEventIn  # noqa: E402


def to_contract(rec: dict):
    """One DoorEvent line (vision/door/events.py) -> MovementEventIn | UnknownEventIn."""
    when = datetime.fromtimestamp(float(rec["occurred_at"]), tz=timezone.utc)
    conf = min(1.0, max(0.0, float(rec.get("confidence", 0.0))))
    uid = UUID(rec["event_uid"])
    if rec.get("employee_code"):
        return MovementEventIn(event_uid=uid, employee_code=rec["employee_code"], event_type=Direction(rec["direction"]),
                               occurred_at=when, camera_id=rec["camera_id"], track_id=int(rec["track_id"]), confidence=conf)
    return UnknownEventIn(event_uid=uid, occurred_at=when, camera_id=rec["camera_id"],
                          direction=Direction(rec["direction"]) if rec.get("direction") else None, confidence=conf)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default="data/events.jsonl")
    ap.add_argument("--db-url", default=None)
    args = ap.parse_args()

    path = Path(args.file)
    if not path.is_file():
        print(f"No such file: {path}  (run scripts/run_door.py first)")
        return 1

    settings = Settings.from_env()
    factory = make_session_factory(make_engine(args.db_url or settings.database_url))
    counts: Counter[str] = Counter()

    with factory() as session:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                ev = to_contract(json.loads(line))
            except (ValueError, KeyError) as exc:
                counts["bad_line"] += 1
                print(f"line {n}: skipped ({exc})")
                continue
            if isinstance(ev, MovementEventIn):
                res = ingest_movement(session, ev, tz=settings.tz, overnight=settings.allow_overnight)
                key = res.status.value + ("+anomaly" if res.is_anomalous else "")
            else:
                key = "unknown_person_" + ingest_unknown(session, ev).status.value
            counts[key] += 1

    print("Done:", dict(counts) if counts else "nothing to ingest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
