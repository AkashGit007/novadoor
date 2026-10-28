from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database.models import AuditLog, User
from ..security.passwords import hash_password

ROLES = ("ADMIN", "VIEWER")
_USERNAME = re.compile(r"^[A-Za-z0-9_.@-]{3,100}$")


def create_user(session: Session, username: str, password: str, role: str = "VIEWER") -> User:
    username = username.strip()
    if not _USERNAME.match(username):
        raise ValueError("username: 3-100 characters, letters/digits/_ . @ - only")
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if session.scalar(select(User.id).where(User.username == username)) is not None:
        raise ValueError(f"user {username!r} already exists")
    user = User(username=username, password_hash=hash_password(password), role=role)
    session.add(user)
    session.commit()
    return user


def log_action(session: Session, *, user_id: int | None, action: str, entity: str, entity_id: str | None = None,
               ip: str | None = None, details: dict | None = None) -> None:
    """Append an audit record (commits). Never put passwords, tokens or biometric data in `details`."""
    session.add(AuditLog(user_id=user_id, action=action, entity=entity, entity_id=entity_id, ip=ip, details=details))
    session.commit()
