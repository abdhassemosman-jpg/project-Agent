"""Password hashing (scrypt), server-side sessions and a small login throttle. Standard library only."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Optional

from .db import ex, q1

SESSION_DAYS = 30
SESSION_COOKIE = "sl_session"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn: sqlite3.Connection, user_id: int, now: datetime) -> str:
    token = secrets.token_urlsafe(32)
    ex(
        conn,
        "INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?,?,?)",
        (_hash_token(token), user_id, (now + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")),
    )
    return token


def user_for_token(conn: sqlite3.Connection, token: Optional[str], now: datetime) -> Optional[dict]:
    if not token:
        return None
    row = q1(
        conn,
        "SELECT u.id, u.email, u.name, u.lang, u.created_at, s.expires_at FROM sessions s "
        "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (_hash_token(token),),
    )
    if not row:
        return None
    if row["expires_at"] < now.isoformat(timespec="seconds"):
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))
        return None
    row.pop("expires_at")
    return row


def destroy_session(conn: sqlite3.Connection, token: Optional[str]) -> None:
    if token:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))


class LoginThrottle:
    """Max ``limit`` failed logins per key inside ``window`` seconds (in-memory, per process)."""

    def __init__(self, limit: int = 8, window: int = 300):
        self.limit, self.window = limit, window
        self._fails: dict[str, list[float]] = {}

    def blocked(self, key: str) -> bool:
        now = time.time()
        recent = [t for t in self._fails.get(key, []) if now - t < self.window]
        self._fails[key] = recent
        return len(recent) >= self.limit

    def fail(self, key: str) -> None:
        self._fails.setdefault(key, []).append(time.time())

    def clear(self, key: str) -> None:
        self._fails.pop(key, None)
