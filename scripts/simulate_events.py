"""Fake door events for demos / dashboard development. No camera needed.

    python scripts/simulate_events.py --employees 12 --days 14 --create-employees     # create SIM001.. and post events
    python scripts/simulate_events.py --codes E001 E002 --days 5                      # use real, already-seeded people
    python scripts/simulate_events.py --employees 5 --days 3 --to-file data\\sim.jsonl    # write a file, post nothing
    python scripts/simulate_events.py --purge --yes                                    # delete ALL simulated data

Events go through the real API (/internal/events), so they exercise the same rules as camera events.
They use camera_id "simulator" and employee codes starting with SIM, which is how --purge finds them.
Needs the backend running (scripts/run_backend.py) and SERVICE_API_KEY in .env.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vision.simulation.generator import SIM_CAMERA, SIM_PREFIX, generate_events  # noqa: E402

PATHS = {"event": "/internal/events", "unknown": "/internal/unknown-events"}


def post(base: str, key: str, kind: str, payload: dict, timeout: float = 10.0) -> tuple[int, str]:
    req = urllib.request.Request(base.rstrip("/") + PATHS[kind], data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Service-Key": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read() or b"{}")
            return r.status, str(body.get("status", ""))
    except urllib.error.HTTPError as e:
        return e.code, ""


def purge(db_url: str | None) -> dict[str, int]:
    """Remove everything the simulator created: its events, unknown events, and SIM* employees (and their days)."""
    from sqlalchemy import delete, select

    from backend.app.core.config import Settings
    from backend.app.database.models import Attendance, Employee, EmployeePresence, MovementEvent, UnknownEvent
    from backend.app.database.session import make_engine, make_session_factory

    factory = make_session_factory(make_engine(db_url or Settings.from_env().database_url))
    with factory() as s:
        ids = list(s.scalars(select(Employee.id).where(Employee.employee_code.like(f"{SIM_PREFIX}%"))))
        n = {}
        n["movement_events"] = s.execute(delete(MovementEvent).where(
            (MovementEvent.camera_id == SIM_CAMERA) | (MovementEvent.employee_id.in_(ids)))).rowcount
        n["unknown_events"] = s.execute(delete(UnknownEvent).where(UnknownEvent.camera_id == SIM_CAMERA)).rowcount
        if ids:
            n["attendance"] = s.execute(delete(Attendance).where(Attendance.employee_id.in_(ids))).rowcount
            s.execute(delete(EmployeePresence).where(EmployeePresence.employee_id.in_(ids)))
            n["employees"] = s.execute(delete(Employee).where(Employee.id.in_(ids))).rowcount
        s.commit()
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend-url", default=None, help="default: BACKEND_URL from .env, else http://127.0.0.1:8000")
    ap.add_argument("--employees", type=int, default=0, help="simulate SIM001..SIMnnn")
    ap.add_argument("--codes", nargs="*", default=[], help="simulate these existing employee codes instead")
    ap.add_argument("--days", type=int, default=7, help="how many days back, ending today")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--create-employees", action="store_true", help="create the SIM employees in the database first")
    ap.add_argument("--to-file", metavar="FILE", help="write events as JSON lines and do not post")
    ap.add_argument("--purge", action="store_true", help="delete all simulated data")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--db-url", default=None)
    args = ap.parse_args()

    from dotenv import load_dotenv
    load_dotenv()

    if args.purge:
        if not args.yes:
            print("This deletes every SIM* employee and every event from camera 'simulator'. Re-run with --yes.")
            return 1
        print("Purged:", purge(args.db_url))
        return 0

    codes = list(args.codes) or [f"{SIM_PREFIX}{i:03d}" for i in range(1, args.employees + 1)]
    if not codes:
        ap.error("give --employees N or --codes ...")
    if not 1 <= args.days <= 366:
        ap.error("--days must be 1..366")
    today = datetime.now(timezone.utc).astimezone().date()
    events = generate_events(codes, today - timedelta(days=args.days - 1), today, seed=args.seed)
    kinds = Counter(e.kind for e in events)
    print(f"Generated {len(events)} events ({kinds['event']} movements, {kinds['unknown']} unknown) "
          f"for {len(codes)} people over {args.days} day(s).")

    if args.to_file:
        Path(args.to_file).parent.mkdir(parents=True, exist_ok=True)
        with open(args.to_file, "w", encoding="utf-8") as f:
            for e in events:
                f.write(json.dumps({"kind": e.kind, **e.payload}) + "\n")
        print(f"Wrote {args.to_file}. Nothing was posted.")
        return 0

    if args.create_employees:
        from backend.app.core.config import Settings
        from backend.app.database.session import make_engine, make_session_factory
        from backend.app.services.employee_service import upsert_employee
        factory = make_session_factory(make_engine(args.db_url or Settings.from_env().database_url))
        with factory() as s:
            for c in codes:
                upsert_employee(s, c, f"Simulated {c[len(SIM_PREFIX):] or c}", "Simulation", None)
        print(f"Employees ready: {codes[0]} .. {codes[-1]}")

    key = os.getenv("SERVICE_API_KEY", "")
    if not key:
        print("SERVICE_API_KEY is missing from .env (run scripts/make_secrets.py).")
        return 1
    base = args.backend_url or os.getenv("BACKEND_URL") or "http://127.0.0.1:8000"
    results: Counter = Counter()
    for e in events:
        try:
            code, status = post(base, key, e.kind, e.payload)
        except OSError as exc:
            print(f"Cannot reach the backend at {base}: {exc}\nStart it with scripts/run_backend.py and retry.")
            return 1
        if code == 401:
            print("HTTP 401: SERVICE_API_KEY does not match the running backend.")
            return 1
        results[f"{code} {status}".strip()] += 1
    print("Backend answers:", dict(results))
    if any(k.endswith("unregistered_employee") for k in results):
        print("Some codes are not in the database. Add --create-employees or run scripts/seed_employees.py.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
