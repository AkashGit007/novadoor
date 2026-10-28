from __future__ import annotations

import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timezone

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..core.config import Settings
from ..database.models import User
from ..security.tokens import decode_access_token

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class AuthUser:
    id: int
    username: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "ADMIN"


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def current_user(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> AuthUser:
    """Validate the bearer token, then re-check the user in the database (disabled users lose access at once).

    Uses its own short-lived session so long-lived streaming responses never hold a DB connection.
    """
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated",
                                 headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    data = decode_access_token(creds.credentials, secret=request.app.state.settings.jwt_secret)
    if data is None:
        raise unauthorized
    with request.app.state.session_factory() as s:
        user = s.get(User, data.user_id)
        if user is None or not user.active:
            raise unauthorized
        return AuthUser(user.id, user.username, user.role)


def require_admin(user: AuthUser = Depends(current_user)) -> AuthUser:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin role required")
    return user


def require_service_key(request: Request, x_service_key: str | None = Header(default=None)) -> None:
    expected = request.app.state.settings.service_api_key
    if not x_service_key or not secrets.compare_digest(x_service_key.encode(), expected.encode()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid service key")


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def office_today(settings: Settings) -> date:
    return datetime.now(timezone.utc).astimezone(settings.tz).date()
