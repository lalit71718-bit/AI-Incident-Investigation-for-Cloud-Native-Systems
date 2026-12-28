from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import auth, body, db, guard, org_routes, repo

router = APIRouter(prefix="/api/auth")


def _err(status: int, message: str, **headers):
    return JSONResponse({"error": message}, status_code=status, headers=headers or None)


def _throttle(request: Request, bucket: str, per_visitor: int, global_limit: int, email: str | None = None):
    """Login and sign-up are always rate limited when login is on (guards against password guessing and sign-up floods)."""
    on = auth.required() or guard.is_public()
    if not on:
        return None
    wait = guard.check_rate(request, bucket, per_visitor, global_limit, always=True, also=[(f"{bucket}:email:{email}", 5)] if email else None)
    return _err(429, f"Too many attempts. Try again in {wait} seconds.", **{"Retry-After": str(wait)}) if wait else None


@router.post("/signup")
async def signup(request: Request):
    if (limited := _throttle(request, "signup", 5, 30)):
        return limited
    b = await body.read(request)
    email = auth.normalize_email(b.get("email"))
    if not email:
        return _err(400, "Enter a valid email address.")
    if problem := auth.password_problem(b.get("password")):
        return _err(400, problem)
    if isinstance(b.get("name"), (dict, list)):
        return _err(400, "The name must be text.")
    name = str(b.get("name") or "").strip()[:80] or email.split("@")[0]

    def work():
        with db.connect() as conn:
            if auth.find_user(conn, email):
                return None
            u = auth.create_user(conn, email, b["password"], name)
            token = auth.create_session(conn, u["id"])
            repo.add_audit(conn, None, None, "account_created", f"Account created for {email}", actor=email)
            conn.commit()
            return u, token

    made = await run_in_threadpool(work)
    if made is None:
        return _err(409, "An account with this email already exists. Sign in instead.")
    resp = JSONResponse({"user": auth.public_user(made[0])}, status_code=201)
    auth.set_cookie(resp, made[1])
    return resp


@router.post("/login")
async def login(request: Request):
    b = await body.read(request)
    email = auth.normalize_email(b.get("email"))
    if (limited := _throttle(request, "login", 10, 60, email)):
        return limited
    pw = b.get("password")
    if not email or not isinstance(pw, str) or not pw or len(pw) > auth.MAX_PASSWORD:
        return _err(401, "Invalid email or password.")

    def work():
        with db.connect() as conn:
            u = auth.check_login(conn, email, pw)
            if not u:
                return None
            token = auth.create_session(conn, u["id"])
            repo.add_audit(conn, None, None, "login", f"Signed in: {email}", actor=email)
            conn.commit()
            return u, token

    ok = await run_in_threadpool(work)
    if ok is None:
        return _err(401, "Invalid email or password.")  # same message for unknown email and wrong password
    resp = JSONResponse({"user": auth.public_user(ok[0])})
    auth.set_cookie(resp, ok[1])
    return resp


@router.post("/logout")
async def logout(request: Request):
    token = auth.request_token(request)

    def work():
        with db.connect() as conn:
            auth.delete_session(conn, token)
            conn.commit()

    await run_in_threadpool(work)
    resp = JSONResponse({"ok": True})
    auth.clear_cookie(resp)
    return resp


@router.get("/me")
async def me(request: Request):
    u = getattr(request.state, "user", None)
    return {"authRequired": auth.required(), "user": auth.public_user(u) if u else None, **org_routes.me_payload(request)}
