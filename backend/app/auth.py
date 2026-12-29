"""Email + password login for the prototype.

What it is: accounts in PostgreSQL, salted scrypt password hashes (standard library, no extra dependency), random
session tokens stored only as SHA-256 hashes, HttpOnly SameSite=Lax cookies, logout and expiry enforced on the server.
What it is not: no password reset, no email verification, no multi-factor authentication, no account lockout beyond rate
limits. Treat it as prototype-grade access control, not production identity management.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Request
from fastapi.responses import JSONResponse

from . import guard

COOKIE = "aegis_session"
SESSION_HOURS = 24
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,189}\.[^@\s]{2,24}$")
MIN_PASSWORD, MAX_PASSWORD = 10, 128

# Reachable without a session even when login is required.
OPEN_PATHS = {"/api/health", "/api/auth/signup", "/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/invitations/preview"}


def required() -> bool:
    """Login is required when AEGIS_REQUIRE_AUTH is on, and also on a public deployment unless explicitly set to 0."""
    v = os.environ.get("AEGIS_REQUIRE_AUTH", "").strip().lower()
    if v in ("1", "true", "yes"):
        return True
    if v in ("0", "false", "no"):
        return False
    return guard.is_public()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode("utf8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, maxmem=64 * 1024 * 1024, dklen=32)
    b = lambda x: base64.b64encode(x).decode("ascii")  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b(salt)}${b(h)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, want = stored.split("$")
        if scheme != "scrypt":
            return False
        got = hashlib.scrypt(password.encode("utf8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), maxmem=64 * 1024 * 1024, dklen=32)
        return hmac.compare_digest(got, base64.b64decode(want))
    except (ValueError, TypeError):
        return False


# Used to spend the same time on unknown emails as on known ones, so response time does not reveal which emails exist.
_DUMMY_HASH = hash_password("not-a-real-password")


def normalize_email(email: object) -> str | None:
    e = str(email or "").strip().lower()
    return e if len(e) <= 254 and EMAIL_RE.match(e) else None


def password_problem(password: object) -> str | None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        return f"Password must be at least {MIN_PASSWORD} characters."
    if len(password) > MAX_PASSWORD:
        return f"Password must be at most {MAX_PASSWORD} characters."
    return None


def public_user(u: dict) -> dict:
    return {"id": str(u["id"]), "email": u["email"], "name": u["display_name"]}


def create_user(conn, email: str, password: str, name: str) -> dict:
    uid = str(uuid.uuid4())
    return conn.execute(
        "INSERT INTO users (id,email,display_name,password_hash) VALUES (%s,%s,%s,%s) RETURNING id,email,display_name",
        (uid, email, name, hash_password(password)),
    ).fetchone()


def find_user(conn, email: str) -> dict | None:
    return conn.execute("SELECT id,email,display_name,password_hash FROM users WHERE lower(email)=lower(%s)", (email,)).fetchone()


def check_login(conn, email: str, password: str) -> dict | None:
    u = find_user(conn, email)
    ok = verify_password(password, u["password_hash"] if u else _DUMMY_HASH)
    return u if (u and ok) else None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf8")).hexdigest()


def create_session(conn, user_id) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute("DELETE FROM sessions WHERE expires_at < now()")
    conn.execute(
        "INSERT INTO sessions (token_hash,user_id,expires_at) VALUES (%s,%s,%s)",
        (_digest(token), str(user_id), datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)),
    )
    return token


def user_for_token(conn, token: str | None) -> dict | None:
    if not token:
        return None
    return conn.execute(
        """SELECT u.id,u.email,u.display_name,s.expires_at,
                  (SELECT coalesce(json_agg(json_build_object('id',o.id,'name',o.name,'role',m.role,'created',o.created_at,
                      'site',(SELECT c.url FROM live_checks c WHERE c.org_id=o.id ORDER BY c.created_at LIMIT 1)) ORDER BY m.created_at, o.id), '[]'::json)
                   FROM memberships m JOIN organizations o ON o.id = m.org_id WHERE m.user_id = u.id AND o.closed_at IS NULL) AS orgs
           FROM sessions s JOIN users u ON u.id = s.user_id
           WHERE s.token_hash=%s AND s.expires_at > now()""",
        (_digest(token),),
    ).fetchone()


# Signed-in users seen in the last minute, so that a page that makes several calls asks the database once.
# Signing out, a role change or a removal clears the entry at once in this process. With several API processes, another one can
# show pages from its own copy for up to CACHE_S. Requests that change something never use this cache (see session_gate).
CACHE_S = 60
_CACHE_MAX = 1000
_seen: dict[str, tuple[float, dict]] = {}


def cached_user(token: str) -> dict | None:
    hit = _seen.get(_digest(token))
    return hit[1] if hit and time.time() < hit[0] else None


def remember_user(token: str, user: dict | None) -> dict | None:
    if user:
        if len(_seen) >= _CACHE_MAX:
            _seen.clear()
        _seen[_digest(token)] = (min(time.time() + CACHE_S, user["expires_at"].timestamp()), user)
    return user


def forget_user(user_id) -> None:
    for k in [k for k, (_, u) in list(_seen.items()) if str(u["id"]) == str(user_id)]:
        _seen.pop(k, None)


def forget_everyone() -> None:
    _seen.clear()


def delete_session(conn, token: str | None) -> None:
    if token:
        _seen.pop(_digest(token), None)
        conn.execute("DELETE FROM sessions WHERE token_hash=%s", (_digest(token),))


def set_cookie(resp: JSONResponse, token: str) -> None:
    resp.set_cookie(COOKIE, token, max_age=SESSION_HOURS * 3600, httponly=True, samesite="lax", secure=guard.is_public(), path="/")


def clear_cookie(resp: JSONResponse) -> None:
    resp.delete_cookie(COOKIE, path="/")


def seed_demo_user(conn) -> bool:
    """Optional shared demo account from AEGIS_DEMO_EMAIL / AEGIS_DEMO_PASSWORD (set in server settings, never in the repo)."""
    email, pw = normalize_email(os.environ.get("AEGIS_DEMO_EMAIL")), os.environ.get("AEGIS_DEMO_PASSWORD")
    if not email or password_problem(pw):
        return False
    if find_user(conn, email):
        return False
    create_user(conn, email, pw, "Demo reviewer")
    return True


def request_token(request: Request) -> str | None:
    return request.cookies.get(COOKIE)
