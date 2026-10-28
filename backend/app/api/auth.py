from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import Settings
from ..database.models import User
from ..security.passwords import verify_password
from ..security.tokens import create_access_token
from ..services.user_service import log_action
from .deps import AuthUser, client_ip, current_user, get_session, get_settings
from .schemas import LoginIn, MeOut, TokenOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, request: Request, session: Session = Depends(get_session),
          settings: Settings = Depends(get_settings)) -> TokenOut:
    ip = client_ip(request)
    key = f"{ip}|{body.username.strip().lower()}"
    throttle = request.app.state.login_throttle
    if throttle.blocked(key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed logins. Try again in a few minutes.")

    user = session.scalar(select(User).where(User.username == body.username.strip()))
    ok = verify_password(body.password, user.password_hash if user else None)
    if not (ok and user is not None and user.active):
        throttle.record_failure(key)
        log_action(session, user_id=None, action="login_failed", entity="user", entity_id=body.username.strip()[:64], ip=ip)
        # Same message whether the user exists, the password is wrong, or the account is disabled.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect username or password")

    throttle.reset(key)
    log_action(session, user_id=user.id, action="login", entity="user", entity_id=str(user.id), ip=ip)
    token = create_access_token(user_id=user.id, username=user.username, role=user.role,
                                secret=settings.jwt_secret, minutes=settings.access_token_minutes)
    return TokenOut(access_token=token, expires_in=settings.access_token_minutes * 60,
                    username=user.username, role=user.role)


@router.get("/me", response_model=MeOut)
def me(user: AuthUser = Depends(current_user)) -> MeOut:
    return MeOut(username=user.username, role=user.role)
