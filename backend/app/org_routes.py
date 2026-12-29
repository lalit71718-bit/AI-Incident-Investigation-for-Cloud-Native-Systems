"""Companies, members and invitations. Company endpoints act only on tenancy's current company."""
from __future__ import annotations

import hashlib
import secrets
import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import auth, body, db, detection, guard, live_checks, mail, repo, slack, websites
from .tenancy import ORIGINAL_ORG, RANK, ROLES, AccessError, Ctx, current, require, set_cookie

router = APIRouter(prefix="/api")
INVITE_DAYS = 7
MAX_OWNED, MAX_CLOSED, MAX_PEOPLE = 10, 40, 200  # against abuse; plan limits come later


def _bad(message: str, status: int = 400):
    return AccessError(status, message, "invalid")


_body = body.read


def _name(value, what: str) -> str:
    if isinstance(value, (dict, list)):
        raise _bad(f"{what} must be text.")
    n = " ".join(str(value or "").split())
    if not 2 <= len(n) <= 80:
        raise _bad(f"{what} must have 2 to 80 characters.")
    return n


def _uuid(value) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise _bad("Not found.", 404) from None


def _role(value) -> str:
    if not isinstance(value, str) or value not in ROLES:
        raise _bad("Unknown role.")
    return value


def _user(request: Request) -> dict:
    u = getattr(request.state, "user", None)
    if not u:
        raise AccessError(401, "Sign in required", "sign_in")
    return u


def _limit(request: Request, bucket: str, each: int, everyone: int) -> None:
    if auth.required() and (wait := guard.check_rate(request, bucket, each, everyone, always=True)):
        raise AccessError(429, f"Too many requests. Try again in {wait} seconds.", "rate_limit")


def _digest(token) -> str:
    return hashlib.sha256(str(token or "").encode("utf8")).hexdigest()


async def _tx(fn):
    def work():
        with db.connect() as conn:
            return fn(conn)

    return await run_in_threadpool(work)


# ---------- companies ----------

def _name_is_free(conn, user_id: str | None, name: str, org_id: str) -> None:
    """Nobody gets two companies with one name: in the list of companies they could not be told apart."""
    if not user_id:
        return
    conn.execute("SELECT 1 FROM users WHERE id=%s FOR UPDATE", (user_id,))  # two attempts at the same moment: the second one waits and sees the first
    same = conn.execute("""SELECT o.id,o.name,m.role,o.created_at,(SELECT c.url FROM live_checks c WHERE c.org_id=o.id ORDER BY c.created_at LIMIT 1) AS site
                           FROM memberships m JOIN organizations o ON o.id=m.org_id WHERE m.user_id=%s AND lower(o.name)=lower(%s) AND o.id<>%s AND o.closed_at IS NULL ORDER BY o.created_at""", (user_id, name, org_id)).fetchall()
    if same:
        raise AccessError(409, f"You already have a company called {same[0]['name']}. Open it, or use another name.", "name_taken",
                          {"companies": [{"id": str(o["id"]), "name": o["name"], "role": o["role"], "created": o["created_at"].isoformat(), "site": o["site"]} for o in same]})


@router.post("/orgs")
async def create_org(request: Request):
    """`website` may be left out. If it is already on AEGIS, no company is made and the answer says how to use the existing one."""
    user = _user(request)
    _limit(request, "org-create", 5, 30)
    b = await _body(request)
    name = _name(b.get("name"), "The company name")
    if sum(1 for o in user["orgs"] if o["role"] == "owner") >= MAX_OWNED:
        raise _bad(f"One account can own at most {MAX_OWNED} companies.")
    url = await websites.read(b["website"]) if b.get("website") not in (None, "") else None
    oid = str(uuid.uuid4())

    def work(conn):
        conn.execute("SELECT 1 FROM users WHERE id=%s FOR UPDATE", (user["id"],))  # before the first INSERT, which would hold a weaker lock on the same row
        conn.execute("INSERT INTO organizations (id,name,created_by) VALUES (%s,%s,%s)", (oid, name, user["id"]))
        conn.execute("INSERT INTO memberships (org_id,user_id,role) VALUES (%s,%s,'owner')", (oid, user["id"]))
        repo.add_audit(conn, oid, None, "organization_created", f"Company created: {name}", actor=user["email"])
        if url:
            websites.add(conn, oid, user["id"], user["email"], websites.site(url)[:80], url)
        _name_is_free(conn, user["id"], name, oid)  # last: a website that is taken says more

    await _tx(work)
    if url:
        live_checks.changed()
    auth.forget_user(user["id"])
    resp = JSONResponse({"org": {"id": oid, "name": name, "role": "owner"}}, status_code=201)
    set_cookie(resp, oid)
    return resp


@router.post("/orgs/switch")
async def switch_org(request: Request):
    user, wanted = _user(request), (await _body(request)).get("orgId")
    hit = next((o for o in user["orgs"] if o["id"] == wanted), None)
    if not hit:
        raise AccessError(403, "You do not have access to this company.", "not_a_member")
    resp = JSONResponse({"org": hit})
    set_cookie(resp, hit["id"])
    return resp


@router.get("/orgs/workspace")
def workspace(ctx: Ctx = Depends(require("read"))):
    """Company and people. Invitations (the latest one per address) are shown only to those who manage members."""
    with db.read() as conn:
        members = conn.execute(
            "SELECT u.id,u.email,u.display_name,m.role,m.created_at FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.org_id=%s ORDER BY m.created_at", (ctx.org_id,)).fetchall()
        invites = conn.execute(
            """SELECT * FROM (SELECT DISTINCT ON (lower(email)) id,email,role,invited_by,created_at,expires_at,
                 CASE WHEN status='pending' AND expires_at <= now() THEN 'expired' ELSE status END AS status
                 FROM invitations WHERE org_id=%s ORDER BY lower(email), status='pending' DESC, created_at DESC) latest
               ORDER BY status IN ('pending','expired') DESC, created_at DESC LIMIT %s""", (ctx.org_id, MAX_PEOPLE + 50)).fetchall() if ctx.can("members:manage") else []
    return {
        "org": ctx.public(),
        "you": ctx.user_id,
        "sendsEmail": mail.enabled(),
        "roles": [{"id": r, "label": label, "canGive": ctx.can("members:manage") and RANK[r] >= RANK[ctx.role]} for r, label in ROLES.items()],
        "members": [{"id": str(m["id"]), "email": m["email"], "name": m["display_name"], "role": m["role"], "since": m["created_at"].isoformat()} for m in members],
        "invitations": [{"id": str(i["id"]), "email": i["email"], "role": i["role"], "status": i["status"], "invitedBy": i["invited_by"], "expiresAt": i["expires_at"].isoformat()} for i in invites],
    }


@router.patch("/orgs/current")
async def update_org(request: Request, ctx: Ctx = Depends(require("org:update"))):
    name = _name((await _body(request)).get("name"), "The company name")

    def work(conn):
        _name_is_free(conn, ctx.user_id, name, ctx.org_id)
        conn.execute("UPDATE organizations SET name=%s WHERE id=%s", (name, ctx.org_id))
        repo.add_audit(conn, ctx.org_id, None, "organization_updated", f"Company renamed from {ctx.org_name} to {name}", actor=ctx.email)

    await _tx(work)
    auth.forget_everyone()  # the name is part of every member's cached entry
    return {"org": {"id": ctx.org_id, "name": name}}


# ---------- closing a company ----------
# Closed: in nobody's list, no live checks, no alerts, no telemetry, no GitHub messages, no invitations. Everything stored stays, and an owner can open it again.

def _changed(org_id: str) -> None:
    from .telemetry_routes import keys  # it imports this file

    auth.forget_everyone()
    keys.forget()
    detection.drop(org_id)
    live_checks.changed()


@router.post("/orgs/close")
async def close_org(ctx: Ctx = Depends(require("org:close"))):
    if ctx.org_id == ORIGINAL_ORG:
        raise _bad("This is the first workspace of this server. It receives alerts from outside and cannot be closed.", 409)

    def work(conn):
        if conn.execute("SELECT count(*) AS n FROM memberships m JOIN organizations o ON o.id=m.org_id WHERE m.user_id=%s AND m.role='owner' AND o.closed_at IS NOT NULL", (ctx.user_id,)).fetchone()["n"] >= MAX_CLOSED:
            raise _bad(f"One account can have at most {MAX_CLOSED} closed companies.", 409)
        if not conn.execute("UPDATE organizations SET closed_at=now() WHERE id=%s AND closed_at IS NULL RETURNING 1", (ctx.org_id,)).fetchone():
            raise _bad("This company is closed already.", 409)
        repo.add_audit(conn, ctx.org_id, None, "organization_closed", f"Company closed: {ctx.org_name}", actor=ctx.email)

    await _tx(work)
    _changed(ctx.org_id)
    return {"ok": True}


@router.get("/orgs/closed")
def closed_orgs(request: Request):
    """The closed companies that this person owns and can open again."""
    with db.read() as conn:
        rows = conn.execute("""SELECT o.id,o.name,m.role,o.created_at,o.closed_at,(SELECT c.url FROM live_checks c WHERE c.org_id=o.id ORDER BY c.created_at LIMIT 1) AS site
                               FROM memberships m JOIN organizations o ON o.id=m.org_id WHERE m.user_id=%s AND m.role='owner' AND o.closed_at IS NOT NULL ORDER BY o.closed_at DESC""", (_user(request)["id"],)).fetchall()
    return {"companies": [{"id": str(o["id"]), "name": o["name"], "role": o["role"], "created": o["created_at"].isoformat(), "closed": o["closed_at"].isoformat(), "site": o["site"]} for o in rows]}


@router.post("/orgs/reopen")
async def reopen_org(request: Request):
    user = _user(request)
    _limit(request, "org-create", 5, 30)
    oid = _uuid((await _body(request)).get("orgId"))
    if sum(1 for o in user["orgs"] if o["role"] == "owner") >= MAX_OWNED:
        raise _bad(f"One account can own at most {MAX_OWNED} companies.")

    def work(conn):
        conn.execute("SELECT 1 FROM users WHERE id=%s FOR UPDATE", (user["id"],))
        o = conn.execute("""SELECT o.name,o.closed_at FROM organizations o JOIN memberships m ON m.org_id=o.id
                            WHERE o.id=%s AND m.user_id=%s AND m.role='owner' AND o.closed_at IS NOT NULL FOR UPDATE OF o""", (oid, user["id"])).fetchone()
        if not o:
            raise _bad("Not found.", 404)
        try:
            _name_is_free(conn, user["id"], o["name"], oid)
        except AccessError:
            raise _bad(f"You have an open company called {o['name']}. Rename or close that one first.", 409) from None
        lost = websites.reopen(conn, oid, o["closed_at"])
        conn.execute("UPDATE organizations SET closed_at=NULL WHERE id=%s", (oid,))
        repo.add_audit(conn, oid, None, "organization_reopened", f"Company opened again: {o['name']}" + (f". Used by another company now, so no longer checked: {', '.join(lost)}" if lost else ""), actor=user["email"])
        return o["name"], lost

    name, lost = await _tx(work)
    _changed(oid)
    resp = JSONResponse({"org": {"id": oid, "name": name, "role": "owner"}, "websitesLost": lost})
    set_cookie(resp, oid)
    return resp


# ---------- members ----------

def _member_for_change(conn, ctx: Ctx, user_id: str) -> dict:
    """The member's row, after locking the company so that two changes cannot remove the last owner together."""
    conn.execute("SELECT 1 FROM organizations WHERE id=%s FOR UPDATE", (ctx.org_id,))
    m = conn.execute("SELECT m.role,u.email FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.org_id=%s AND m.user_id=%s", (ctx.org_id, user_id)).fetchone()
    if not m:
        raise _bad("This person is not a member.", 404)
    return m


def _keep_an_owner(conn, ctx: Ctx, member: dict) -> None:
    if member["role"] == "owner" and conn.execute("SELECT count(*) AS n FROM memberships WHERE org_id=%s AND role='owner'", (ctx.org_id,)).fetchone()["n"] < 2:
        raise _bad("A company needs at least one owner. Make someone else an owner first.", 409)


@router.patch("/orgs/members/{user_id}")
async def change_role(user_id: str, request: Request, ctx: Ctx = Depends(require("members:manage"))):
    uid, role = _uuid(user_id), _role((await _body(request)).get("role"))

    def work(conn):
        m = _member_for_change(conn, ctx, uid)
        if RANK[m["role"]] < RANK[ctx.role] or RANK[role] < RANK[ctx.role]:
            raise AccessError(403, "You cannot give or change a role above your own.", "forbidden")
        if role == m["role"]:
            return
        if role != "owner":
            _keep_an_owner(conn, ctx, m)
        conn.execute("UPDATE memberships SET role=%s WHERE org_id=%s AND user_id=%s", (role, ctx.org_id, uid))
        repo.add_audit(conn, ctx.org_id, None, "role_changed", f"{m['email']}: {ROLES[m['role']]} to {ROLES[role]}", actor=ctx.email)

    await _tx(work)
    auth.forget_user(uid)
    return {"ok": True, "role": role}


@router.delete("/orgs/members/{user_id}")
async def remove_member(user_id: str, ctx: Ctx = Depends(require("read"))):
    """Members with the right role remove others; everyone may leave."""
    uid = _uuid(user_id)
    leaving = uid == ctx.user_id
    if not leaving:
        ctx.check("members:manage")

    def work(conn):
        m = _member_for_change(conn, ctx, uid)
        if RANK[m["role"]] < RANK[ctx.role]:
            raise AccessError(403, "You cannot remove someone with a role above your own.", "forbidden")
        _keep_an_owner(conn, ctx, m)
        conn.execute("DELETE FROM memberships WHERE org_id=%s AND user_id=%s", (ctx.org_id, uid))
        repo.add_audit(conn, ctx.org_id, None, "member_left" if leaving else "member_removed", f"{m['email']} {'left' if leaving else 'was removed'} ({ROLES[m['role']]})", actor=ctx.email)

    await _tx(work)
    auth.forget_user(uid)
    return {"ok": True}


# ---------- invitations ----------

@router.post("/orgs/invitations")
async def invite(request: Request, ctx: Ctx = Depends(require("members:manage"))):
    _limit(request, "invite", 20, 100)
    b = await _body(request)
    email, role = auth.normalize_email(b.get("email")), _role(b.get("role"))
    if not email:
        raise _bad("Enter a valid email address.")
    if RANK[role] < RANK[ctx.role]:
        raise AccessError(403, "You cannot give a role above your own.", "forbidden")
    token, iid = secrets.token_urlsafe(32), str(uuid.uuid4())

    def work(conn):
        conn.execute("SELECT 1 FROM organizations WHERE id=%s FOR UPDATE", (ctx.org_id,))
        if conn.execute("SELECT 1 FROM memberships m JOIN users u ON u.id=m.user_id WHERE m.org_id=%s AND lower(u.email)=%s", (ctx.org_id, email)).fetchone():
            raise _bad("This person is already a member.", 409)
        n = conn.execute("SELECT (SELECT count(*) FROM memberships WHERE org_id=%s) + (SELECT count(*) FROM invitations WHERE org_id=%s AND status='pending') AS n", (ctx.org_id, ctx.org_id)).fetchone()["n"]
        if n >= MAX_PEOPLE:
            raise _bad(f"A company can have at most {MAX_PEOPLE} people for now.", 409)
        conn.execute("UPDATE invitations SET status='revoked' WHERE org_id=%s AND lower(email)=%s AND status='pending'", (ctx.org_id, email))
        conn.execute(
            "INSERT INTO invitations (id,org_id,email,role,token_hash,invited_by,expires_at) VALUES (%s,%s,%s,%s,%s,%s,now() + make_interval(days => %s))",
            (iid, ctx.org_id, email, role, _digest(token), ctx.email or repo.ACTOR, INVITE_DAYS))
        repo.add_audit(conn, ctx.org_id, None, "member_invited", f"{email} invited as {ROLES[role]}", actor=ctx.email)

    await _tx(work)
    return JSONResponse(await _send(ctx, iid, email, role, token), status_code=201)


async def _send(ctx: Ctx, iid: str, email: str, role: str, token: str) -> dict:
    """Only after the invitation is stored. The answer always has the link, so a failed email loses nothing."""
    def send():
        with db.read() as conn:
            group = slack.group(conn, ctx.org_id)
        return mail.send_invitation(ctx.org_name, role, ROLES[role], ctx.email or repo.ACTOR, email, token, INVITE_DAYS, group)

    emailed, note = await run_in_threadpool(send)
    return {"id": iid, "email": email, "role": role, "token": token, "validDays": INVITE_DAYS, "emailed": emailed, "emailNote": note}


@router.post("/orgs/invitations/{invitation_id}/resend")
async def resend_invitation(invitation_id: str, request: Request, ctx: Ctx = Depends(require("members:manage"))):
    """A new link and a new end date for a waiting or expired invitation. Only a hash is stored, so the old link cannot be sent again; it stops working."""
    _limit(request, "invite", 20, 100)
    iid, token = _uuid(invitation_id), secrets.token_urlsafe(32)

    def work(conn):
        i = conn.execute("SELECT email,role FROM invitations WHERE id=%s AND org_id=%s AND status='pending' FOR UPDATE", (iid, ctx.org_id)).fetchone()
        if not i:
            raise _bad("This invitation is not waiting any more. Invite the person again.", 404)
        if RANK[i["role"]] < RANK[ctx.role]:
            raise AccessError(403, "You cannot give a role above your own.", "forbidden")
        conn.execute("UPDATE invitations SET token_hash=%s, invited_by=%s, expires_at=now() + make_interval(days => %s) WHERE id=%s", (_digest(token), ctx.email or repo.ACTOR, INVITE_DAYS, iid))
        repo.add_audit(conn, ctx.org_id, None, "invitation_resent", f"New invitation link for {i['email']} as {ROLES[i['role']]}", actor=ctx.email)
        return i

    i = await _tx(work)
    return await _send(ctx, iid, i["email"], i["role"], token)


@router.delete("/orgs/invitations/{invitation_id}")
async def revoke_invitation(invitation_id: str, ctx: Ctx = Depends(require("members:manage"))):
    iid = _uuid(invitation_id)

    def work(conn):
        r = conn.execute("UPDATE invitations SET status='revoked' WHERE id=%s AND org_id=%s AND status='pending' RETURNING email", (iid, ctx.org_id)).fetchone()
        if not r:
            raise _bad("This invitation no longer exists.", 404)
        repo.add_audit(conn, ctx.org_id, None, "invitation_revoked", f"Invitation for {r['email']} withdrawn", actor=ctx.email)

    await _tx(work)
    return {"ok": True}


def _open_invitation(conn, token) -> dict:
    r = conn.execute(
        """SELECT i.id,i.org_id,i.email,i.role,i.invited_by,o.name FROM invitations i JOIN organizations o ON o.id=i.org_id
           WHERE i.token_hash=%s AND i.status='pending' AND i.expires_at > now() AND o.closed_at IS NULL FOR UPDATE OF i""", (_digest(token),)).fetchone()
    if not r:
        raise _bad("This invitation is not valid any more. Ask for a new link.", 404)
    return r


@router.post("/invitations/preview")
async def preview_invitation(request: Request):
    """Works without a session: whoever holds the secret link may see who invites whom."""
    _limit(request, "invite-open", 20, 200)
    token = (await _body(request)).get("token")
    i = await _tx(lambda conn: _open_invitation(conn, token))
    user = getattr(request.state, "user", None)
    return {"company": i["name"], "email": i["email"], "roleLabel": ROLES[i["role"]], "invitedBy": i["invited_by"], "signedInAs": user["email"] if user else None}


@router.post("/invitations/{answer}")
async def answer_invitation(answer: str, request: Request):
    if answer not in ("accept", "decline"):
        raise _bad("Not found.", 404)
    user = _user(request)
    _limit(request, "invite-open", 20, 200)
    token = (await _body(request)).get("token")

    def work(conn):
        i = _open_invitation(conn, token)
        if i["email"].lower() != user["email"].lower():
            raise AccessError(403, f"This invitation is for {i['email']}. Sign in with that address.", "wrong_account")
        conn.execute("UPDATE invitations SET status=%s WHERE id=%s", ("accepted" if answer == "accept" else "declined", i["id"]))
        if answer == "accept":
            conn.execute("INSERT INTO memberships (org_id,user_id,role) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (i["org_id"], user["id"], i["role"]))
        repo.add_audit(conn, str(i["org_id"]), None, f"invitation_{'accepted' if answer == 'accept' else 'declined'}", f"{user['email']} {'joined as ' + ROLES[i['role']] if answer == 'accept' else 'declined the invitation'}", actor=user["email"])
        return i

    i = await _tx(work)
    auth.forget_user(user["id"])
    resp = JSONResponse({"ok": True, "company": i["name"]})
    if answer == "accept":
        set_cookie(resp, str(i["org_id"]))
    return resp


def me_payload(request: Request) -> dict:
    """For /api/auth/me: which companies the person belongs to and which one is open."""
    user = getattr(request.state, "user", None)
    try:
        ctx = current(request) if user or not auth.required() else None
    except AccessError:
        ctx = None
    return {"org": ctx.public() if ctx else None, "orgs": (user or {}).get("orgs") or []}
