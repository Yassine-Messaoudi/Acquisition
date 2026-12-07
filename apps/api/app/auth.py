"""Owner authentication: argon2 passwords, hashed revocable session tokens, CSRF header check."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db, utcnow
from .models import LoginAttempt, User, UserSession, Workspace
from .shared import DomainError, new_token, sha256_hex

SESSION_COOKIE = "caw_session"
CSRF_COOKIE = "caw_csrf"
_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    if len(pw) < 12:
        raise DomainError("weak_password", "Use a password of at least 12 characters.", 422)
    return _ph.hash(pw)


@dataclass
class Principal:
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    email: str
    display_name: str
    session_id: uuid.UUID
    csrf_token: str


def create_owner(db: Session, email: str, password: str, display_name: str, workspace_name: str) -> User:
    if db.scalar(select(func.count()).select_from(User)) > 0:
        raise DomainError("owner_exists", "An owner already exists; this deployment supports one owner.", 409)
    ws = Workspace(name=workspace_name)
    db.add(ws)
    db.flush()
    user = User(workspace_id=ws.id, email=email.strip().lower(), password_hash=hash_password(password), display_name=display_name)
    db.add(user)
    db.flush()
    return user


def set_owner_password(db: Session, email: str, password: str) -> int:
    """Operator command: give the existing owner a new password and sign out every open session. Returns sessions revoked."""
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        raise DomainError("owner_not_found", "No account has this email address; nothing was changed.", 404)
    user.password_hash = hash_password(password)
    now = utcnow()
    open_sessions = db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))).all()
    for sess in open_sessions:
        sess.revoked_at = now
    db.flush()
    return len(open_sessions)


def login(db: Session, email: str, password: str) -> tuple[str, str, User]:
    settings = get_settings()
    email = email.strip().lower()
    window = utcnow() - timedelta(minutes=15)
    failures = db.scalar(
        select(func.count()).select_from(LoginAttempt).where(
            LoginAttempt.email == email, LoginAttempt.succeeded.is_(False), LoginAttempt.created_at > window
        )
    )
    if failures >= settings.login_max_failures:
        raise DomainError("login_rate_limited", "Too many failed sign-in attempts. Wait 15 minutes and try again.", 429)
    user = db.scalar(select(User).where(User.email == email))
    ok = False
    if user is not None:
        try:
            ok = _ph.verify(user.password_hash, password)
        except (VerifyMismatchError, InvalidHashError):
            ok = False
    db.add(LoginAttempt(email=email, succeeded=ok))
    if not ok or user is None:
        db.commit()
        raise DomainError("invalid_credentials", "Email or password is incorrect.", 401)
    token = new_token()
    csrf = new_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=sha256_hex(token),
            csrf_token=csrf,
            expires_at=utcnow() + timedelta(hours=settings.session_hours),
        )
    )
    db.commit()
    return token, csrf, user


def logout(db: Session, principal: Principal) -> None:
    s = db.get(UserSession, principal.session_id)
    if s and s.revoked_at is None:
        s.revoked_at = utcnow()
        db.commit()


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise DomainError("not_authenticated", "Sign in to continue.", 401)
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == sha256_hex(token))
    ).first()
    if row is None:
        raise DomainError("not_authenticated", "Your session is no longer valid. Sign in again.", 401)
    sess, user = row
    if sess.revoked_at is not None or sess.expires_at <= utcnow():
        raise DomainError("session_expired", "Your session expired. Sign in again.", 401)
    if request.method not in SAFE_METHODS:
        header = request.headers.get("x-csrf-token")
        if not header or header != sess.csrf_token:
            raise DomainError("csrf_failed", "The request was missing a valid CSRF token. Reload the page.", 403)
    return Principal(
        user_id=user.id,
        workspace_id=user.workspace_id,
        email=user.email,
        display_name=user.display_name,
        session_id=sess.id,
        csrf_token=sess.csrf_token,
    )
