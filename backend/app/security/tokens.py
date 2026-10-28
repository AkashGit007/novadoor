from __future__ import annotations

import time
from dataclasses import dataclass

import jwt

ALGORITHM = "HS256"


@dataclass(frozen=True, slots=True)
class TokenData:
    user_id: int
    username: str
    role: str


def create_access_token(*, user_id: int, username: str, role: str, secret: str, minutes: int,
                        now: float | None = None) -> str:
    issued = int(now if now is not None else time.time())
    return jwt.encode({"sub": str(user_id), "username": username, "role": role,
                       "iat": issued, "exp": issued + minutes * 60}, secret, algorithm=ALGORITHM)


def decode_access_token(token: str, *, secret: str) -> TokenData | None:
    """Return the token's data, or None if it is expired, forged, malformed or uses another algorithm."""
    try:
        payload = jwt.decode(token, secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
        return TokenData(int(payload["sub"]), str(payload.get("username", "")), str(payload.get("role", "")))
    except (jwt.PyJWTError, ValueError, KeyError):
        return None
