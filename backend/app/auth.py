"""Accounts and sessions. bcrypt password hashing, opaque random session tokens (only their SHA-256 is stored),
httpOnly + SameSite=Lax cookies, CSRF header check on state-changing requests, login throttling."""
from __future__ import annotations

import base64
import hashlib
import re
import secrets
import time
from collections import defaultdict, deque
from typing import Any

import bcrypt
from fastapi import Depends, HTTPException, Request

from . import config
from .db import sqlite

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")
_attempts: dict[str, deque] = defaultdict(deque)
THROTTLE_MAX, THROTTLE_WINDOW = 8, 600


def _prehash(pw: str) -> bytes:
    # sha256 -> base64 keeps every password under bcrypt's 72-byte limit without truncating entropy
    return base64.b64encode(hashlib.sha256(pw.encode("utf-8")).digest())


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(_prehash(pw), bcrypt.gensalt(rounds=12)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(_prehash(pw), hashed.encode())
    except ValueError:
        return False


def validate_credentials(name: str | None, email: str, password: str, registering: bool) -> str | None:
    if not EMAIL_RE.match(email or ""):
        return "Enter a valid email address."
    if registering:
        if not name or not (1 <= len(name.strip()) <= 80):
            return "Enter your name (up to 80 characters)."
        if len(password) < 8:
            return "Use a password of at least 8 characters."
    if len(password) > 128:
        return "Password is too long (128 characters maximum)."
    return None


def throttled(key: str) -> bool:
    now = time.time()
    q = _attempts[key]
    while q and now - q[0] > THROTTLE_WINDOW:
        q.popleft()
    return len(q) >= THROTTLE_MAX


def record_failure(key: str) -> None:
    _attempts[key].append(time.time())


def clear_failures(key: str) -> None:
    _attempts.pop(key, None)


def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    with sqlite.connect() as con:
        con.execute("INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?,?, datetime('now', ?))", (_th(token), user_id, f"+{config.SESSION_DAYS} days"))
    return token


def destroy_session(token: str | None) -> None:
    if token:
        with sqlite.connect() as con:
            con.execute("DELETE FROM sessions WHERE token_hash=?", (_th(token),))


def user_from_token(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    with sqlite.connect() as con:
        r = con.execute("""SELECT u.id, u.name, u.email FROM sessions s JOIN users u ON u.id=s.user_id
                           WHERE s.token_hash=? AND s.expires_at > datetime('now')""", (_th(token),)).fetchone()
    return dict(r) if r else None


# ---- FastAPI dependencies
def current_user(request: Request) -> dict[str, Any] | None:
    return user_from_token(request.cookies.get(config.SESSION_COOKIE))


def require_user(user: dict[str, Any] | None = Depends(current_user)) -> dict[str, Any]:
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in to continue.")
    return user


def csrf_guard(request: Request) -> None:
    """State-changing requests must carry a custom header (cross-site forms cannot set it) and a same-origin Origin."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if request.headers.get("x-requested-with") != "subscope":
            raise HTTPException(status_code=403, detail="Missing CSRF header.")
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1] != request.headers.get("host"):
            raise HTTPException(status_code=403, detail="Cross-origin request rejected.")
