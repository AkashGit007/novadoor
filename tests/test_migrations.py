"""The Alembic migration must produce exactly the schema the models describe (PostgreSQL only)."""
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import text

from backend.app.database.base import Base
from backend.app.database.session import make_engine

PG_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_DATABASE_URL not set")

ROOT = Path(__file__).resolve().parent.parent


def _cfg() -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "backend" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", PG_URL.replace("%", "%%"))
    return cfg


def _wipe(engine):
    Base.metadata.drop_all(engine)
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))


def test_migration_matches_models_and_downgrades_cleanly():
    engine = make_engine(PG_URL)
    _wipe(engine)
    try:
        command.upgrade(_cfg(), "head")
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
        assert diff == [], f"models and migration disagree: {diff}"
        command.downgrade(_cfg(), "base")
        with engine.connect() as conn:
            left = conn.execute(text("SELECT count(*) FROM information_schema.tables "
                                     "WHERE table_schema='public' AND table_name <> 'alembic_version'")).scalar()
        assert left == 0
    finally:
        _wipe(engine)
        engine.dispose()
