"""FastAPI application factory.

Run:  python scripts/run_backend.py            (or: uvicorn backend.app.main:create_app --factory)
Docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from .api import attendance, auth, employees, events, internal, live, visitors
from .core.config import Settings
from .database.session import make_engine, make_session_factory
from .security.throttle import LoginThrottle
from .services.broadcaster import Broadcaster


def create_app(settings: Settings | None = None, session_factory: sessionmaker[Session] | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate_for_serving()
    if session_factory is None:
        session_factory = make_session_factory(make_engine(settings.database_url))

    app = FastAPI(title="NovaDoor Attendance API", version="0.7.0")
    app.state.settings = settings
    app.state.session_factory = session_factory
    app.state.broadcaster = Broadcaster()
    app.state.login_throttle = LoginThrottle()

    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])

    for module in (auth, employees, attendance, events, internal, live, visitors):
        app.include_router(module.router)

    @app.get("/api/health", tags=["health"])
    def health():
        try:
            with session_factory() as s:
                s.execute(text("SELECT 1"))
        except Exception:                                    # noqa: BLE001
            return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
        return {"status": "ok", "database": "ok"}

    # Production: serve the built dashboard (cd frontend; npm run build) from the same address as the API.
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True), name="dashboard")

    return app
