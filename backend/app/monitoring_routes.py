"""The Monitoring page: live checks, where alerts go, and "I'm on it"."""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import alerts, body, changes, db, detection, guard, live_checks, mail, rehearsal, repo, slack, telemetry_store, websites
from .org_routes import _bad, _name, _tx, _uuid
from .tenancy import AccessError, Ctx, require

router = APIRouter(prefix="/api")


@router.get("/monitoring")
def overview(ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        checks = conn.execute("SELECT id,name,url,state,changed_at,incident_id FROM live_checks WHERE org_id=%s ORDER BY created_at", (ctx.org_id,)).fetchall()
        s = conn.execute("SELECT email_on, slack_url IS NOT NULL AS slack FROM alert_settings WHERE org_id=%s", (ctx.org_id,)).fetchone() or {"email_on": True, "slack": False}
        group = slack.group(conn, ctx.org_id)
        watched = detection.overview(conn, ctx.org_id)
        sources = conn.execute("SELECT id,repo,created_at,last_at FROM code_sources WHERE org_id=%s ORDER BY created_at", (ctx.org_id,)).fetchall()
        muted = bool(ctx.user_id and conn.execute("SELECT 1 FROM alert_mutes WHERE org_id=%s AND user_id=%s", (ctx.org_id, ctx.user_id)).fetchone())
    out = []
    for c in checks:
        r = live_checks.last(str(c["id"]))
        out.append({"id": str(c["id"]), "name": c["name"], "url": c["url"], "state": c["state"] if r or c["state"] == "down" else "waiting", "since": c["changed_at"].isoformat() if c["changed_at"] else None, "incidentId": c["incident_id"],
                    "last": {"at": r.at.isoformat(), "ok": r.ok, "ms": r.ms, "said": r.said} if r else None})
    return {"detection": watched, "code": [{"id": str(c["id"]), "repo": c["repo"], "last": c["last_at"].isoformat() if c["last_at"] else None} for c in sources], "checks": out, "canManage": ctx.can("telemetry:manage"), "maxChecks": live_checks.MAX_PER_COMPANY,
            "alerts": {"email": s["email_on"], "slack": s["slack"] or group is not None, "slackGroup": group, "slackButton": slack.app() is not None, "emailReady": mail.enabled(), "youGetThem": ctx.role in alerts.ROLES, "muted": muted}}


@router.get("/setup")
def setup(ctx: Ctx = Depends(require("read"))):
    """How far the company is with its set-up. Everybody may see it; only owners and admins can do the steps."""
    with db.read() as conn:
        n = conn.execute("""SELECT (SELECT count(*) FROM live_checks WHERE org_id=%(o)s) AS checks, (SELECT count(*) FROM memberships WHERE org_id=%(o)s) AS people,
                            (SELECT count(*) FROM alert_settings WHERE org_id=%(o)s AND slack_url IS NOT NULL) AS pasted""", {"o": ctx.org_id}).fetchone()
        slack_on = bool(n["pasted"]) or slack.group(conn, ctx.org_id) is not None
        conns = conn.execute("SELECT id,name,environment,data_class,last_received_at FROM telemetry_connections WHERE org_id=%s AND revoked_at IS NULL AND data_class <> 'historical' ORDER BY created_at", (ctx.org_id,)).fetchall()
        got = conn.execute("SELECT connection_id,service,kind FROM telemetry_sources WHERE org_id=%s AND accepted > 0 AND last_received_at > now() - interval '15 minutes' ORDER BY service", (ctx.org_id,)).fetchall()
        refused = conn.execute("SELECT connection_id,reason,sum(count)::bigint AS n FROM telemetry_failures WHERE org_id=%s AND last_at > now() - interval '15 minutes' GROUP BY 1,2 ORDER BY 3 DESC LIMIT 20", (ctx.org_id,)).fetchall()
        watched = {(d["environment"], d["source"]): d["state"] for d in detection.overview(conn, ctx.org_id)}
        full = telemetry_store.is_full(conn, ctx.org_id)
    now, out = datetime.now(timezone.utc), []
    for c in conns:
        mine = [r for r in got if r["connection_id"] == c["id"]]
        fresh = c["last_received_at"] and now - c["last_received_at"] < timedelta(minutes=5)
        out.append({"id": str(c["id"]), "name": c["name"], "environment": c["environment"], "source": c["data_class"],
                    "state": "waiting" if not c["last_received_at"] else "silent" if not fresh else SEEN.get(watched.get((c["environment"], c["data_class"])), "learning"),
                    "services": sorted({r["service"] for r in mine}), "signals": {k: any(r["kind"] == v for r in mine) for k, v in (("logs", "log"), ("metrics", "metric"), ("traces", "span"))},
                    "refused": [r["reason"] for r in refused if r["connection_id"] == c["id"]]})
    return {"canManage": ctx.can("telemetry:manage"), "website": n["checks"] > 0, "slack": slack_on, "people": n["people"], "telemetry": out, "full": full}


# The state of the automatic detection, in the words of the set-up page. Everything else is still "learning".
SEEN = {"ok": "on", "suspicious": "on", "trouble": "on", "off": "off", "too much data": "too much data"}


@router.post("/monitoring/checks")
async def add_check(request: Request, ctx: Ctx = Depends(require("telemetry:manage"))):
    b = await body.read(request)
    name = _name(b.get("name"), "The name")
    url = await websites.read(b.get("url"))
    if guard.limiter.check(f"live-check:{ctx.org_id}", 20, 3600):
        raise _bad("Too many changes. Try again in an hour.", 429)
    cid = await _tx(lambda conn: websites.add(conn, ctx.org_id, ctx.user_id, ctx.email, name, url))
    live_checks.changed()
    return JSONResponse({"id": cid, "name": name, "url": url}, status_code=201)


@router.delete("/monitoring/checks/{check_id}")
async def remove_check(check_id: str, ctx: Ctx = Depends(require("telemetry:manage"))):
    cid = _uuid(check_id)

    def work(conn):
        r = conn.execute("DELETE FROM live_checks WHERE id=%s AND org_id=%s RETURNING name,url", (cid, ctx.org_id)).fetchone()
        if not r:
            raise _bad("This live check no longer exists.", 404)
        repo.add_audit(conn, ctx.org_id, None, "live_check_removed", f"Live check removed: {r['name']}, {r['url']}", actor=ctx.email)

    await _tx(work)
    live_checks.changed()
    return {"ok": True}


@router.patch("/monitoring/alerts")
async def change_alerts(request: Request, ctx: Ctx = Depends(require("telemetry:manage"))):
    """`email`: on or off for the company. `slackUrl`: a new address, or null to disconnect. `slackInvite`: Slack's link for new members, or null."""
    b = await body.read(request)
    if "email" in b and not isinstance(b["email"], bool):
        raise _bad("email must be true or false.")
    url = b.get("slackUrl")
    if url is not None and not (isinstance(url, str) and alerts.SLACK.fullmatch(url := url.strip())):
        raise _bad("This is not a Slack webhook address. It begins with https://hooks.slack.com/services/.")
    invite = b.get("slackInvite")
    if invite is not None and not (isinstance(invite, str) and slack.INVITE.fullmatch(invite := invite.strip())):
        raise _bad("This is not an invite link of Slack. It begins with https://join.slack.com/t/.")
    if not {"email", "slackUrl", "slackInvite"} & set(b):
        raise _bad("Nothing to change.")

    def work(conn):
        who = ctx.email or repo.ACTOR
        conn.execute("INSERT INTO alert_settings (org_id,updated_by) VALUES (%s,%s) ON CONFLICT DO NOTHING", (ctx.org_id, who))
        if "email" in b:
            conn.execute("UPDATE alert_settings SET email_on=%s, updated_by=%s, updated_at=now() WHERE org_id=%s", (b["email"], who, ctx.org_id))
            repo.add_audit(conn, ctx.org_id, None, "alerts_changed", f"Alert emails switched {'on' if b['email'] else 'off'}", actor=ctx.email)
        if "slackUrl" in b:
            if url:
                conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (url,))  # two companies at the same moment
                if conn.execute("SELECT 1 FROM alert_settings WHERE slack_url=%s AND org_id<>%s", (url, ctx.org_id)).fetchone():
                    raise HTTPException(409, "Another company already uses this Slack group. Every company needs its own: make a new channel with its own webhook address.")
            conn.execute("UPDATE alert_settings SET slack_url=%s, updated_by=%s, updated_at=now() WHERE org_id=%s", (url, who, ctx.org_id))
            conn.execute("UPDATE slack_connections SET token=NULL WHERE org_id=%s", (ctx.org_id,))  # a pasted address replaces the button, and null means no Slack at all
            repo.add_audit(conn, ctx.org_id, None, "alerts_changed", "Slack connected for alerts" if url else "Slack disconnected", actor=ctx.email)
        if "slackInvite" in b:
            if not conn.execute("UPDATE slack_connections SET invite=%s WHERE org_id=%s AND token IS NOT NULL RETURNING 1", (invite, ctx.org_id)).fetchone():
                raise HTTPException(409, "Connect Slack first.")
            repo.add_audit(conn, ctx.org_id, None, "alerts_changed", "Slack invite link saved for the members" if invite else "Slack invite link removed", actor=ctx.email)

    await _tx(work)
    return {"ok": True}


@router.post("/monitoring/alerts/test")
async def test_alert(ctx: Ctx = Depends(require("telemetry:manage"))):
    """A test message to Slack and to the person who asks, never to the others."""
    if guard.limiter.check(f"alert-test:{ctx.org_id}", 5, 3600):
        raise _bad("Too many tests. Try again in an hour.", 429)

    def work():
        with db.read() as conn:
            s = conn.execute("SELECT email_on, slack_url FROM alert_settings WHERE org_id=%s", (ctx.org_id,)).fetchone() or {"email_on": True, "slack_url": None}
        head, lines, out = "Test alert", ["This is only a test. Nothing is broken.", "A real alert names the service, the problem and the time."], []
        sent = alerts.to_slack(ctx.org_id, s["slack_url"], f"{ctx.org_name}: {head}", lines)
        if sent:
            out.append({"to": "Slack", "ok": sent[0], "note": sent[1]})
        if s["email_on"] and ctx.email:
            ok, note = alerts.email(ctx.org_name, ctx.email, head, lines, None)
            out.append({"to": "email", "ok": ok, "note": note})
        return {"results": out}

    return await run_in_threadpool(work)


@router.post("/monitoring/slack/start")
def slack_start(ctx: Ctx = Depends(require("telemetry:manage"))):
    """The address of the page at Slack where the person allows AEGIS."""
    try:
        return {"url": slack.start(ctx.org_id, ctx.user_id)}
    except slack.SlackError as e:
        raise _bad(str(e), 409) from None


@router.post("/monitoring/slack/finish")
async def slack_finish(request: Request, ctx: Ctx = Depends(require("telemetry:manage"))):
    """Slack sent the person back with a code that works once."""
    b = await body.read(request)
    code, state = b.get("code"), b.get("state")
    if not (isinstance(code, str) and isinstance(state, str) and 0 < len(code) < 500 and len(state) < 300):
        raise _bad("Slack's answer is not complete. Choose Connect Slack again.")
    if guard.limiter.check(f"slack-connect:{ctx.org_id}", 10, 3600):
        raise _bad("Too many tries. Try again in an hour.", 429)

    def work():
        slack.check_state(state, str(ctx.org_id), ctx.user_id)
        return slack.finish(str(ctx.org_id), ctx.org_name, code, ctx.email or repo.ACTOR)

    try:
        return await run_in_threadpool(work)
    except slack.SlackError as e:
        raise _bad(str(e), 400 if e.code in ("bad_state", "invalid_code", "code_already_used") else 409) from None


@router.patch("/monitoring/me")
async def mute(request: Request, ctx: Ctx = Depends(require("read"))):
    """Everyone decides about their own emails."""
    on = (await body.read(request)).get("muted")
    if not isinstance(on, bool):
        raise _bad("muted must be true or false.")
    if not ctx.user_id:
        raise _bad("Sign in to choose this.")
    sql = "INSERT INTO alert_mutes (org_id,user_id) SELECT org_id,user_id FROM memberships WHERE org_id=%s AND user_id=%s ON CONFLICT DO NOTHING" if on else "DELETE FROM alert_mutes WHERE org_id=%s AND user_id=%s"
    await _tx(lambda conn: conn.execute(sql, (ctx.org_id, ctx.user_id)) and None)
    return {"ok": True, "muted": on}


@router.post("/incidents/{incident_id}/ack")
async def on_it(incident_id: str, ctx: Ctx = Depends(require("investigate"))):
    """The first person who says "I'm on it" counts, so that two do not do the same work."""
    if "\x00" in incident_id:
        raise _bad("unknown incident", 404)

    def work(conn):
        inc = conn.execute("SELECT title FROM incidents WHERE id=%s AND org_id=%s", (incident_id, ctx.org_id)).fetchone()  # samples belong to nobody
        if not inc:
            raise AccessError(404, "unknown incident", "not_found")
        who = ctx.email or repo.ACTOR
        new = conn.execute("INSERT INTO incident_acks (incident_id,org_id,who) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING who", (incident_id, ctx.org_id, who)).fetchone()
        if new:
            repo.add_audit(conn, ctx.org_id, incident_id, "incident_acknowledged", f"{who} is working on it", actor=ctx.email)
        a = conn.execute("SELECT who,at FROM incident_acks WHERE incident_id=%s", (incident_id,)).fetchone()
        return bool(new), inc["title"], a

    new, title, a = await _tx(work)
    if new:
        alerts.later(lambda: alerts.send(ctx.org_id, incident_id, f"{a['who']} is on it", [title], emails=False))
    return {"new": new, "ack": {"by": a["who"], "at": a["at"].isoformat()}}


# ---------- automatic detection ----------
@router.patch("/monitoring/detection")
async def watch(request: Request, ctx: Ctx = Depends(require("telemetry:manage"))):
    b = await body.read(request)
    env, source, on = b.get("environment"), b.get("source"), b.get("watch")
    if not isinstance(env, str) or source not in ("live", "synthetic") or not isinstance(on, bool):
        raise _bad("environment, source and watch are required.")

    def work(conn):
        if not detection.switch(conn, ctx.org_id, env, source, on):
            raise _bad("Not found.", 404)
        repo.add_audit(conn, ctx.org_id, None, "detection_switched", f"Automatic detection for {env} ({source}) switched {'on' if on else 'off'}", actor=ctx.email)

    await _tx(work)
    detection.reload(ctx.org_id, env, source)
    return {"ok": True, "watch": on}


# ---------- code changes from GitHub ----------
@router.post("/monitoring/github", status_code=201)
async def add_source(ctx: Ctx = Depends(require("telemetry:manage"))):
    """The secret is shown once. The repository's name comes from GitHub's first message."""
    sid, secret = str(uuid.uuid4()), secrets.token_urlsafe(32)

    def work(conn):
        conn.execute("SELECT 1 FROM organizations WHERE id=%s FOR UPDATE", (ctx.org_id,))
        if conn.execute("SELECT count(*) AS n FROM code_sources WHERE org_id=%s", (ctx.org_id,)).fetchone()["n"] >= changes.MAX_SOURCES:
            raise _bad(f"A company can connect at most {changes.MAX_SOURCES} repositories.", 409)
        conn.execute("INSERT INTO code_sources (id,org_id,secret,created_by) VALUES (%s,%s,%s,%s)", (sid, ctx.org_id, secret, ctx.email or repo.ACTOR))
        repo.add_audit(conn, ctx.org_id, None, "code_source_added", "A GitHub repository was prepared for code changes", actor=ctx.email)

    await _tx(work)
    return JSONResponse({"id": sid, "path": f"/api/webhooks/github/{sid}", "secret": secret}, status_code=201, headers={"Cache-Control": "no-store"})


@router.delete("/monitoring/github/{source_id}")
async def remove_source(source_id: str, ctx: Ctx = Depends(require("telemetry:manage"))):
    sid = _uuid(source_id)

    def work(conn):
        r = conn.execute("DELETE FROM code_sources WHERE id=%s AND org_id=%s RETURNING repo", (sid, ctx.org_id)).fetchone()
        if not r:
            raise _bad("Not found.", 404)
        repo.add_audit(conn, ctx.org_id, None, "code_source_removed", f"Code changes of {r['repo'] or 'a repository'} are no longer received", actor=ctx.email)

    await _tx(work)
    return {"ok": True}


@router.post("/webhooks/github/{source_id}")
async def github(source_id: str, request: Request):
    """Called by GitHub, without a session. The signature is checked before anything in the message is read; the company comes from the address only."""
    no = JSONResponse({"error": "Unknown address or wrong signature."}, status_code=403)
    try:
        sid = str(uuid.UUID(source_id))
    except ValueError:
        return no
    if guard.limiter.check_all([(f"github:{sid}", 60), ("github:all", 600)]):
        return JSONResponse({"error": "Too many requests."}, status_code=429, headers={"Retry-After": "60"})
    raw = await request.body()
    header, event = request.headers.get("x-hub-signature-256", ""), request.headers.get("x-github-event", "")
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()

    def work():
        with db.read() as conn:
            s = conn.execute("SELECT s.id,s.org_id,s.secret FROM code_sources s JOIN organizations o ON o.id=s.org_id WHERE s.id=%s AND o.closed_at IS NULL", (sid,)).fetchone()
        if not s or not changes.signed(s["secret"], raw, header):
            return no
        if event not in ("ping", "push"):
            return {"stored": False, "reason": "AEGIS reads only pushes."}
        p = changes.read(raw, mime)
        c = changes.push(p) if event == "push" else None
        with db.connect() as conn:
            conn.execute("UPDATE code_sources SET last_at=now(), repo=coalesce(%s, repo) WHERE id=%s", (changes.repo_name(p) or None, sid))
            new = changes.save(conn, s, c) if c else False
        return {"stored": new}

    return await run_in_threadpool(work)


@router.get("/incidents/{incident_id}/changes")
def incident_changes(incident_id: str, ctx: Ctx = Depends(require("read"))):
    if "\x00" in incident_id:
        raise _bad("Not found.", 404)
    with db.read() as conn:
        if not repo.get_incident(conn, ctx.org_id, incident_id):
            raise _bad("Not found.", 404)
        return {"changes": changes.near(conn, ctx.org_id, incident_id), "connected": bool(conn.execute("SELECT 1 FROM code_sources WHERE org_id=%s LIMIT 1", (ctx.org_id,)).fetchone())}


# ---------- failure rehearsal ----------

@router.get("/monitoring/rehearsal")
def rehearsal_state(ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        rows = conn.execute("""SELECT DISTINCT environment, data_class AS source FROM telemetry_connections WHERE org_id=%s AND data_class <> 'historical' AND last_received_at IS NOT NULL ORDER BY 1, 2""", (ctx.org_id,)).fetchall()
    return {"last": rehearsal.last(ctx.org_id), "demos": rehearsal.demos(), "environments": rows, "canRun": ctx.can("investigate")}


@router.post("/monitoring/rehearsal")
async def rehearsal_start(request: Request, ctx: Ctx = Depends(require("investigate"))):
    """Pretend failures on a copy of the normal telemetry. Nothing is stored and nothing is broken."""
    b = await body.read(request)
    demo, env, source, real = b.get("demo"), b.get("environment"), b.get("source"), b.get("real", False)
    if not isinstance(real, bool):
        raise _bad("real must be true or false.")
    if demo is not None:
        if demo not in [d["id"] for d in rehearsal.demos()]:
            raise _bad("Unknown dummy shop.")
    elif real:
        raise _bad("Only the dummy shop has recordings of real failures.")
    elif not isinstance(env, str) or not isinstance(source, str) or not await run_in_threadpool(_sends, ctx.org_id, env, source):
        raise _bad("Choose one of your environments that sends data.")
    if wait := guard.limiter.check(f"rehearsal:{ctx.org_id}", 12, 600):
        return JSONResponse({"error": f"Too many rehearsals. Try again in {wait} seconds."}, status_code=429, headers={"Retry-After": str(wait)})
    r = rehearsal.start(ctx.org_id, env or "dummy-shop", source or "synthetic", demo, real)
    if not r:
        return JSONResponse({"error": "Another rehearsal is at work, or the predictions are not there any more. Please wait a moment, then start again.", "code": "busy"}, status_code=409)
    return {"last": r}


def _sends(org: str, env: str, source: str) -> bool:
    with db.read() as conn:
        return bool(conn.execute("SELECT 1 FROM telemetry_connections WHERE org_id=%s AND environment=%s AND data_class=%s AND data_class <> 'historical' LIMIT 1", (org, env, source)).fetchone())
