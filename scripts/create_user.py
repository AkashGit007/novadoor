"""Create a dashboard login. The password is typed at a hidden prompt (never on the command line).

    python scripts/create_user.py --username admin --role ADMIN
    python scripts/create_user.py --username hr.viewer --role VIEWER

ADMIN : everything (employees, corrections, unknown-person review).
VIEWER: read-only attendance and employee lists.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.app.core.config import Settings  # noqa: E402
from backend.app.database.session import make_engine, make_session_factory  # noqa: E402
from backend.app.security.passwords import MIN_PASSWORD_LENGTH  # noqa: E402
from backend.app.services.user_service import create_user, log_action  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--username", required=True)
    ap.add_argument("--role", choices=["ADMIN", "VIEWER"], default="VIEWER")
    ap.add_argument("--db-url", default=None)
    args = ap.parse_args()

    pw = getpass.getpass(f"Password for {args.username} (min {MIN_PASSWORD_LENGTH} chars): ")
    if pw != getpass.getpass("Repeat password: "):
        print("Passwords do not match.")
        return 1
    factory = make_session_factory(make_engine(args.db_url or Settings.from_env().database_url))
    try:
        with factory() as s:
            user = create_user(s, args.username, pw, args.role)
            log_action(s, user_id=None, action="user_create", entity="user", entity_id=str(user.id), details={"role": args.role})
    except ValueError as exc:
        print(f"Not created: {exc}")
        return 1
    print(f"Created {args.role} user {args.username!r}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
