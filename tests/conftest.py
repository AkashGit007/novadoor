"""Shared fixtures. Backend tests run on SQLite always, and on real PostgreSQL when TEST_DATABASE_URL is set:

    $env:TEST_DATABASE_URL = "postgresql+psycopg://attendance:attendance@localhost:5433/attendance_test"
    .\\.venv\\Scripts\\python.exe -m pytest -v

WARNING: the PostgreSQL test database is wiped between tests. Never point it at your real database.
"""
from __future__ import annotations

import os

import pytest

from backend.app.database.base import Base
from backend.app.database.session import make_engine, make_session_factory

PG_URL = os.getenv("TEST_DATABASE_URL")


def _backends():
    params = ["sqlite"]
    params.append(pytest.param("postgres", marks=pytest.mark.skipif(not PG_URL, reason="TEST_DATABASE_URL not set")))
    return params


@pytest.fixture(autouse=True)
def _no_face_key(monkeypatch):
    """A developer's real FACE_DATA_KEY must never change test behaviour."""
    monkeypatch.delenv("FACE_DATA_KEY", raising=False)


@pytest.fixture(params=_backends())
def engine(request, tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}" if request.param == "sqlite" else PG_URL
    eng = make_engine(url)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def factory(engine):
    return make_session_factory(engine)


@pytest.fixture
def session(factory):
    s = factory()
    yield s
    s.close()
