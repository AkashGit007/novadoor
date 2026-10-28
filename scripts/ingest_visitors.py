"""Load the robot's local visitor log (data/visitors.jsonl) into the database.

    python scripts/ingest_visitors.py
    python scripts/ingest_visitors.py --file data/visitors.jsonl --db-url postgresql+psycopg://...

Safe to run again and again: every visit has a unique id, so repeats are skipped. Use it for visitors the robot
recorded before it was connected to the backend (or while the backend was unreachable and the queue was lost).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app.core.config import Settings  # noqa: E402
from backend.app.database.session import make_engine, make_session_factory  # noqa: E402
from backend.app.services.visitor_service import ingest_visitor  # noqa: E402
from contracts.events import VisitorIn  # noqa: E402
from vision.transport.payload import visitor_to_payload  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", default="data/visitors.jsonl")
    ap.add_argument("--db-url", default=None)
    args = ap.parse_args()

    path = Path(args.file)
    if not path.is_file():
        print(f"No such file: {path}  (the robot writes it when a visitor talks to it)")
        return 1

    settings = Settings.from_env()
    factory = make_session_factory(make_engine(args.db_url or settings.database_url))
    counts: Counter[str] = Counter()

    with factory() as session:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                visitor = VisitorIn(**visitor_to_payload(json.loads(line))[1])
            except (ValueError, KeyError, TypeError) as exc:
                counts["bad_line"] += 1
                print(f"line {n}: skipped ({exc})")
                continue
            counts[ingest_visitor(session, visitor).status.value] += 1

    print("Done:", dict(counts) if counts else "nothing to ingest")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
