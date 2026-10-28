"""Create / update employees in the database. The employee CODE must equal the code used at enrollment.

    python scripts/seed_employees.py --from-enrollment          # import everyone you already enrolled (data/enrollment/*/meta.json)
    python scripts/seed_employees.py --csv employees.csv        # columns: employee_code,name,department,email
    python scripts/seed_employees.py --add EMP0042 --name "Akash D" --department Data
    python scripts/seed_employees.py --list
    python scripts/seed_employees.py --deactivate EMP0042
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from backend.app.core.config import Settings  # noqa: E402
from backend.app.database.models import Employee  # noqa: E402
from backend.app.database.session import make_engine, make_session_factory  # noqa: E402
from backend.app.services.employee_service import deactivate_employee, upsert_employee  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db-url", default=None, help="default: DATABASE_URL from .env / environment")
    ap.add_argument("--from-enrollment", nargs="?", const="data/enrollment", metavar="DIR")
    ap.add_argument("--csv")
    ap.add_argument("--add", metavar="CODE")
    ap.add_argument("--name", default="")
    ap.add_argument("--department", default="")
    ap.add_argument("--email", default=None)
    ap.add_argument("--deactivate", metavar="CODE")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    engine = make_engine(args.db_url or Settings.from_env().database_url)
    factory = make_session_factory(engine)
    rows: list[tuple[str, str, str, str | None]] = []

    if args.from_enrollment:
        root = Path(args.from_enrollment)
        for meta in sorted(root.glob("*/meta.json")):
            m = json.loads(meta.read_text(encoding="utf-8"))
            rows.append((m["code"], m.get("name") or m["code"], m.get("department", ""), None))
        if not rows:
            print(f"No enrolled people found in {root}")
    if args.csv:
        with open(args.csv, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                rows.append((r["employee_code"], r["name"], r.get("department", "") or "", r.get("email") or None))
    if args.add:
        rows.append((args.add, args.name, args.department, args.email))

    with factory() as s:
        for code, name, dept, email in rows:
            try:
                emp, created = upsert_employee(s, code, name, dept, email)
                print(f"{'created' if created else 'updated'}: {emp.employee_code}  {emp.name}")
            except ValueError as exc:
                print(f"SKIPPED {code!r}: {exc}")
        if args.deactivate:
            print("deactivated" if deactivate_employee(s, args.deactivate) else "not found", args.deactivate)
        if args.list or not (rows or args.deactivate):
            for e in s.scalars(select(Employee).order_by(Employee.employee_code)):
                flag = "" if e.active else "  (inactive)"
                print(f"{e.employee_code:<14} {e.name:<28} {e.department}{flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
