"""Backend settings, read from environment variables (and a .env file if present)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

DEFAULT_DB_URL = "postgresql+psycopg://attendance:attendance@localhost:5433/attendance"
MIN_SECRET_LENGTH = 32


class ConfigError(RuntimeError):
    """Raised at startup when a required setting is missing or unsafe."""


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str = DEFAULT_DB_URL
    office_timezone: str = "Asia/Kolkata"
    # False: every office day starts OUTSIDE and an unclosed day is flagged for review.
    # True : a person still inside at midnight is carried into the next day (night shifts).
    allow_overnight: bool = False
    jwt_secret: str = ""                 # signs login tokens. Generate with scripts/make_secrets.py
    service_api_key: str = ""            # what the camera worker sends in X-Service-Key
    access_token_minutes: int = 60
    host_notify_webhook_url: str = ""    # optional: tell a visitor's host through a chat webhook (see services/notifier.py)
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.office_timezone)

    def validate_for_serving(self) -> None:
        """Refuse to start with missing or weak secrets (a guessable JWT secret means anyone can forge an admin)."""
        problems = []
        for name, value in (("JWT_SECRET", self.jwt_secret), ("SERVICE_API_KEY", self.service_api_key)):
            if len(value) < MIN_SECRET_LENGTH:
                problems.append(f"{name} must be set and at least {MIN_SECRET_LENGTH} characters")
        if self.jwt_secret and self.jwt_secret == self.service_api_key:
            problems.append("JWT_SECRET and SERVICE_API_KEY must be different")
        from ..services.notifier import url_problem
        if (bad := url_problem(self.host_notify_webhook_url)):
            problems.append(bad)
        if problems:
            raise ConfigError("; ".join(problems) + ".  Run: python scripts/make_secrets.py")

    @staticmethod
    def from_env() -> "Settings":
        origins = tuple(o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip())
        return Settings(
            database_url=os.getenv("DATABASE_URL", DEFAULT_DB_URL),
            office_timezone=os.getenv("OFFICE_TIMEZONE", "Asia/Kolkata"),
            allow_overnight=os.getenv("ALLOW_OVERNIGHT", "false").strip().lower() in ("1", "true", "yes"),
            jwt_secret=os.getenv("JWT_SECRET", ""),
            service_api_key=os.getenv("SERVICE_API_KEY", ""),
            access_token_minutes=int(os.getenv("ACCESS_TOKEN_MINUTES", "60")),
            host_notify_webhook_url=os.getenv("HOST_NOTIFY_WEBHOOK_URL", "").strip(),
            **({"cors_origins": origins} if origins else {}),
        )
