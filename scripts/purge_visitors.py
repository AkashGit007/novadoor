"""Delete old visitor records (DPDP Act: do not keep personal data longer than needed).

    python scripts/purge_visitors.py --days 90            # DRY RUN: only shows what would be deleted
    python scripts/purge_visitors.py --days 90 --yes      # really deletes (database table AND data/visitors.jsonl)

There is deliberately no default for --days: you decide how long visitors are kept. Run it while nobody is at the door.
Schedule it (Windows Task Scheduler, or cron on the Pi) once you have chosen the number.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app.core.config import Settings  # noqa: E402
from backend.app.database.session import make_engine, make_session_factory  # noqa: E402
from backend.app.services.visitor_service import purge_visitors  # noqa: E402
from robot.visitors import VisitorLog  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, required=True, help="delete visitors older than this many days (at least 1)")
    ap.add_argument("--yes", action="store_true", help="really delete (without it nothing is changed)")
    ap.add_argument("--file", default="data/visitors.jsonl")
    ap.add_argument("--db-url", default=None)
    args = ap.parse_args()
    if args.days < 1:
        print("--days must be at least 1")
        return 1

    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    settings = Settings.from_env()
    factory = make_session_factory(make_engine(args.db_url or settings.database_url))
    with factory() as session:
        in_db = purge_visitors(session, cutoff, dry_run=not args.yes)

    log = VisitorLog(args.file)
    if args.yes:
        in_file = log.purge_older_than(cutoff)
        print(f"Deleted {in_db} visitor(s) from the database and {in_file} from {args.file} (older than {args.days} days).")
    else:
        print(f"DRY RUN: {in_db} visitor(s) in the database are older than {args.days} days. Nothing was deleted. Add --yes to delete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
