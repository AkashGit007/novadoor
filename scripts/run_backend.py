"""Start the backend API.

    python scripts/run_backend.py                  # http://127.0.0.1:8000  (interactive docs at /docs)
    python scripts/run_backend.py --host 0.0.0.0   # reachable from other machines (use HTTPS in front of it)

Before the first run:  alembic upgrade head   |   scripts/make_secrets.py   |   scripts/create_user.py
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn  # noqa: E402
from sqlalchemy import text  # noqa: E402

from backend.app.core.config import ConfigError, Settings  # noqa: E402
from backend.app.database.session import make_engine, make_session_factory  # noqa: E402
from backend.app.main import create_app  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()

    settings = Settings.from_env()
    try:
        settings.validate_for_serving()
    except ConfigError as exc:
        print(f"Cannot start: {exc}")
        return 1

    engine = make_engine(settings.database_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM users LIMIT 1"))
    except Exception as exc:                                    # noqa: BLE001
        msg = str(exc).lower()
        if "does not exist" in msg or "no such table" in msg:
            print("The database has no tables yet. Run:  python -m alembic upgrade head")
        else:
            print("Cannot reach the database. Is Docker running (docker ps)? Check DATABASE_URL in .env.")
            print(f"Details: {type(exc).__name__}")
        return 1

    print(f"NovaDoor API on http://{args.host}:{args.port}   (docs: http://{args.host}:{args.port}/docs)   Ctrl+C to stop")
    uvicorn.run(create_app(settings, make_session_factory(engine)), host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
