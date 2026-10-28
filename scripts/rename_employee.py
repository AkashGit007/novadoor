"""Rename a person everywhere: the enrollment folder (meta.json) AND the employees table.

    python scripts/rename_employee.py E002 "Priya Sharma"
    python scripts/rename_employee.py E002 "Priya Sharma" --department Design

The code (E002) never changes: it links the face samples to the database. Attendance history is kept.
Face samples are not touched. Run it with the backend stopped or running, either is fine.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def update_enrollment_meta(root: Path, code: str, name: str, department: str | None) -> bool:
    """Update <root>/<code>/meta.json. Returns False when that person has no enrollment folder."""
    meta = Path(root) / code / "meta.json"
    if not meta.is_file():
        return False
    data = json.loads(meta.read_text(encoding="utf-8"))
    data["name"] = name
    if department is not None:
        data["department"] = department
    tmp = meta.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, meta)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("code")
    ap.add_argument("name")
    ap.add_argument("--department", default=None)
    ap.add_argument("--enrollment-dir", default="data/enrollment")
    ap.add_argument("--db-url", default=None)
    args = ap.parse_args()

    from backend.app.core.config import Settings
    from backend.app.database.session import make_engine, make_session_factory
    from backend.app.services.employee_service import normalise_code, rename_employee

    try:
        code = normalise_code(args.code)          # also blocks path tricks like ..\other
        name = args.name.strip()
        if not name:
            raise ValueError("name is required")
    except ValueError as exc:
        print(f"Not changed: {exc}")
        return 1
    dept = args.department.strip() if args.department is not None else None

    in_files = update_enrollment_meta(Path(args.enrollment_dir), code, name, dept)
    factory = make_session_factory(make_engine(args.db_url or Settings.from_env().database_url))
    with factory() as s:
        in_db = rename_employee(s, code, name, dept) is not None

    print(f"enrollment meta.json: {'updated' if in_files else 'no folder for this code (skipped)'}")
    print(f"database record:      {'updated' if in_db else 'no employee with this code (skipped)'}")
    if not (in_files or in_db):
        print(f"Nothing found for {code!r}. Check the code with: scripts\\seed_employees.py --list")
        return 1
    print(f"Done: {code} is now {name!r}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
