from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import queue
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from psycopg.types.json import Jsonb
from psycopg_pool import PoolTimeout

from . import alerts, auth, auth_routes, config, db, detection, guard, live_checks, monitoring_routes, org_routes, platform_status, remediation_routes, repo, run_routes, telemetry_routes, webhook
from . import body as json_body
from .core import (
    LIMITS, TOO_LARGE, check_target, check_transition, compare_recovery, endless, gate_state, parse_telemetry_text, redact, redact_items, validate_intake,
)
from .investigate import investigate
from .intelligence import scope as telemetry_scope
from .intelligence.errors import RunError
from .model_identity import ModelIdentityError
from .tenancy import ORIGINAL_ORG, AccessError, Ctx, require
from . import evaluate as ev

DATA_DIR = Path(os.environ.get("AEGIS_DATA_DIR") or Path(__file__).resolve().parent.parent.parent / "data")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.migrate()
    with db.connect() as conn:
        repo.seed_fixtures(conn)
        repo.import_collected(conn, DATA_DIR / "incidents")
        auth.seed_demo_user(conn)
        conn.commit()
    cleaner = asyncio.create_task(telemetry_routes.clean_forever())
    settler = asyncio.create_task(remediation_routes.settle_forever())
    watcher = asyncio.create_task(live_checks.watch_forever())
    detector = asyncio.create_task(detection.watch_forever())
    yield
    cleaner.cancel()
    settler.cancel()
    watcher.cancel()
    detector.cancel()
    db.close_pools()


WEBHOOK_PATH = "/api/webhooks/alertmanager"
GITHUB_PATH = "/api/webhooks/github/"

app = FastAPI(title="AEGIS backend", lifespan=lifespan)
app.include_router(auth_routes.router)
app.include_router(org_routes.router)
app.include_router(telemetry_routes.router)
app.include_router(run_routes.router)
app.include_router(remediation_routes.router)
app.include_router(monitoring_routes.router)


@app.exception_handler(AccessError)
async def access_error(_: Request, e: AccessError):
    return JSONResponse({**e.more, "error": e.message, "code": e.code}, status_code=e.status)


def _lookup_user(token: str, fresh: bool):
    if not fresh and (user := auth.cached_user(token)):
        return user
    with db.read() as conn:
        return auth.remember_user(token, auth.user_for_token(conn, token))


@app.middleware("http")
async def session_gate(request: Request, call_next):
    """Resolves the signed-in user for every API call; when login is required, refuses API calls without a valid session."""
    path = request.url.path
    user = None
    if path.startswith("/api/") and not path.startswith(telemetry_routes.OTLP_PREFIX) and (token := auth.request_token(request)):
        user = await _in_thread(lambda: _lookup_user(token, request.method != "GET"))  # changes are always checked against the current session, membership and role
    request.state.user = user
    # The webhooks and the telemetry intake are called by machines: they have no session and check their own key or signature.
    if auth.required() and path.startswith("/api/") and path not in auth.OPEN_PATHS and path != WEBHOOK_PATH and not path.startswith(GITHUB_PATH) and not path.startswith(telemetry_routes.OTLP_PREFIX) and request.method != "OPTIONS" and not user:
        return JSONResponse({"error": "Sign in required"}, status_code=401)
    return await call_next(request)


@app.middleware("http")
async def limit_body(request: Request, call_next):
    if request.method in ("POST", "PATCH", "PUT", "DELETE") and not request.url.path.startswith(telemetry_routes.OTLP_PREFIX):  # the intake has its own limits
        try:
            size = int(request.headers.get("content-length") or 0)
        except ValueError:
            size = 0
        if size > guard.max_body_bytes():
            return JSONResponse({"error": f"request too large (max {guard.max_body_bytes()} bytes)"}, status_code=413)
    return await call_next(request)


class CountBody:
    """Content-Length can be missing or wrong, so the bytes that arrive are counted as well."""

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope["path"].startswith(telemetry_routes.OTLP_PREFIX):  # the intake has its own limits
            return await self.inner(scope, receive, send)
        size, over, started = 0, False, False

        async def counted():
            nonlocal size, over
            message = await receive()
            size += len(message.get("body") or b"")
            if size > guard.max_body_bytes():
                over = True
                raise HTTPException(413)
            return message

        async def answer(message):
            nonlocal started
            started = True
            await send(message)

        try:
            await self.inner(scope, counted, answer)
        except Exception:
            if not over or started:
                raise
            await JSONResponse({"error": f"request too large (max {guard.max_body_bytes()} bytes)"}, status_code=413)(scope, receive, send)


app.add_middleware(CountBody)


def too_many(wait: int):
    return JSONResponse({"error": f"Too many requests. Try again in {wait} seconds."}, status_code=429, headers={"Retry-After": str(wait)})


def err(status: int, message: str, **extra):
    return JSONResponse({"error": message, **extra}, status_code=status)


def public_result(result: dict, incident: dict, investigation_id: str) -> dict:
    # Only redacted telemetry ever leaves the server; ground truth never does.
    telemetry = redact_items(incident["telemetry"])
    return {**result, "investigationId": investigation_id, "source": incident["source"], "telemetry": telemetry}


def _run_and_store(ctx: Ctx, incident: dict, on_step=None) -> dict:
    allow = True
    if guard.is_public() and config.gemini_key():
        with db.read() as conn:
            allow = repo.gemini_attempts_today(conn) < guard.daily_gemini_cap()
    result = investigate(incident, on_step, allow_gemini=allow)
    with db.connect() as conn:
        inv_id = repo.save_investigation(conn, ctx.org_id, incident["id"], result)
        repo.add_audit(conn, ctx.org_id, incident["id"], "investigation_run", f"Investigation run ({result.get('model') if result['mode'].startswith('gemini') else 'offline rules'}); {len(result['hypotheses'])} hypotheses; retries {result.get('retries', 0)}", actor=ctx.email)
        conn.commit()
    return public_result(result, incident, inv_id)


@app.get("/api/health")
def health():
    """Only says that the process is up. It is called every few seconds, so it must not keep the database awake;
    start-up already fails when the database is unreachable."""
    return {"ok": True}


@app.get("/api/stats")
def stats(ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        return repo.run_stats(conn, ctx.org_id)


@app.get("/api/platform")
def platform(ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        return platform_status.build(conn, ctx.org_id)


@app.get("/api/investigate")
def list_incidents(ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        return {"incidents": repo.list_incidents(conn, ctx.org_id), "geminiConfigured": bool(config.gemini_key()), "backend": "fastapi"}


@app.post("/api/investigate")
async def run_investigation(request: Request, stream: str | None = None, ctx: Ctx = Depends(require("investigate"))):
    if wait := guard.check_rate(request, "investigate", *guard.investigate_limits()):
        return too_many(wait)
    body = await json_body.read(request)
    wanted = str(body.get("incidentId", ""))

    def load():
        with db.read() as conn:
            return repo.get_incident(conn, ctx.org_id, wanted)

    incident = await _in_thread(load)  # never wait for the database on the event loop: it would freeze every other visitor
    if not incident:
        return err(404, "unknown incident")
    if incident["scope"]:  # stored telemetry; everything else is investigated as before
        return await run_routes.start(request, ctx, incident, stream == "1")
    if stream != "1":
        return await _in_thread(lambda: _run_and_store(ctx, incident))

    q: queue.Queue = queue.Queue()

    def work():
        try:
            q.put({"type": "result", "result": _run_and_store(ctx, incident, lambda s: q.put({"type": "step", **s}))})
        except Exception as e:  # noqa: BLE001
            q.put({"type": "error", "error": str(e)})
        q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def gen():
        while (m := q.get()) is not None:
            yield json.dumps(m) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


async def _in_thread(fn):
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(fn)


@app.post("/api/incidents")
async def submit_incident(request: Request, ctx: Ctx = Depends(require("incidents:submit"))):
    if wait := guard.check_rate(request, "submit", *guard.submit_limits()):
        return too_many(wait)
    body = await json_body.read(request)
    v = validate_intake(body.get("title"), body.get("alerts"), body.get("telemetryText"), body.get("window"))
    if not v["ok"]:
        return err(400, v["error"])
    severity = body.get("severity") or None
    if severity is not None and severity not in list(webhook.SEVERITIES):
        return err(400, "severity must be critical, high, medium or low")
    scope = None
    if body.get("telemetryScope") is not None:
        if v["telemetry"] or v["skipped"]:
            return err(400, "Use either stored telemetry or pasted text for one incident, not both.", code="invalid_scope")
        try:
            scope = telemetry_scope.parse(body["telemetryScope"], datetime.now(timezone.utc))
        except RunError as e:
            return run_routes.refusal(e)
        v["window"] = f"{scope['startedAt']:%Y-%m-%d %H:%M} to {f'{scope['endedAt']:%Y-%m-%d %H:%M}' if scope['endedAt'] else 'now'} UTC"
    inc = {"id": f"sub-{uuid.uuid4().hex[:16]}", "title": redact(v["title"]), "window": v["window"], "alerts": [redact(a) for a in v["alerts"]], "telemetry": v["telemetry"], "note": "Submitted by a user through the intake form; no ground truth."}
    def work():
        with db.connect() as conn:
            repo.save_incident(conn, inc, "submitted", provenance={"origin": "user-submitted through the intake form"} | ({"severity": severity} if severity else {}), org_id=ctx.org_id, scope=scope)
            repo.add_audit(conn, ctx.org_id, inc["id"], "incident_submitted", f"Alert submitted: {inc['title']} ({f'stored telemetry of {scope["environment"]}, {scope["source"]}' if scope else f'{len(inc["telemetry"])} telemetry items'})", actor=ctx.email)
            conn.commit()
        alerts.opened(ctx.org_id, inc["id"], inc["title"], severity, inc["alerts"])
        return {
            "incident": {"id": inc["id"], "title": inc["title"], "window": inc["window"], "alerts": inc["alerts"], "source": "submitted", "severity": severity} | ({"scope": repo.scope_json(scope)} if scope else {}),
            "parsedItems": len(inc["telemetry"]),
            "skippedLines": v["skipped"],
            "warning": "No telemetry parsed: the investigation will have nothing to cite." if not inc["telemetry"] and not scope else None,
        }

    return await _in_thread(work)


def _join_alert(conn, org: str, same: dict, inc: dict, built: dict) -> JSONResponse:
    """The automatic detection was faster: the alert becomes a part of its incident. People are told again only when the alert is the first loud one."""
    mark = f"[{inc['id']}]"  # a resend must not be written twice
    if not conn.execute("SELECT 1 FROM audit_log WHERE org_id=%s AND incident_id=%s AND action='alert_joined' AND strpos(detail, %s) > 0", (org, same["id"], mark)).fetchone():
        repo.add_audit(conn, org, same["id"], "alert_joined", f"An alert about the same environment arrived: {'; '.join(inc['alerts'][:5])} {mark}", actor="alertmanager")
        louder = built["severity"] in alerts.LOUD and same["severity"] not in alerts.LOUD
        if louder:
            conn.execute("UPDATE incidents SET provenance = provenance || %s WHERE id=%s AND org_id=%s", (Jsonb({"severity": built["severity"]}), same["id"], org))
        conn.commit()
        if louder:
            alerts.opened(org, same["id"], same["title"], built["severity"], inc["alerts"])
    return JSONResponse({"created": False, "incidentId": same["id"], "reason": "the automatic detection had opened an incident for this environment", "received": built["received"], "alerts": inc["alerts"], "skippedLines": built["skipped"]})


@app.post(WEBHOOK_PATH)
async def alertmanager_webhook(request: Request):
    """Turns one Alertmanager notification (a group of alerts) into one incident. Nothing is investigated or changed automatically.
    A telemetry connection key opens it in the company of that key, with the stored telemetry of its environment. The older server-wide token opens
    it in the original workspace, without stored telemetry."""
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    try:
        source = await telemetry_routes.keys.find(key.strip()) if scheme.lower() == "bearer" and telemetry_routes.KEY.fullmatch(key.strip()) else None
    except (psycopg.OperationalError, PoolTimeout):
        return err(503, "Storage is not available. Send again later.")
    if source and source["revoked_at"]:
        source = None
    if not source and not webhook.token():
        return err(404, "The alert webhook needs the key of a telemetry connection.")
    if wait := guard.check_rate(request, "webhook", *guard.submit_limits(), always=True):
        return too_many(wait)
    if not source and not webhook.authorised(request.headers.get("authorization", "")):
        return err(401, "bad webhook token")
    org = source["org_id"] if source else ORIGINAL_ORG
    body = await json_body.parse(request)
    built = webhook.build_incident(body, org)
    if not built["ok"]:
        return err(400, built["error"])
    inc = built["incident"]
    if not inc:
        return {"created": False, "incidentId": None, "reason": "no firing alerts in this notification"}
    scope = webhook.scope(built["first"], source, datetime.now(timezone.utc)) if source else None
    if scope:
        inc |= {"telemetry": [], "window": f"{scope['startedAt']:%Y-%m-%d %H:%M} to now UTC"}
    what = f"stored telemetry of {scope['environment']}, {scope['source']}, through the connection {source['name']}" if scope else f"{len(inc['telemetry'])} telemetry items"

    def work():
        with db.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (inc["id"],))  # two resends must not both insert
            created = not repo.get_incident(conn, org, inc["id"])
            if created and scope and scope["source"] != "historical" and (same := detection.reported_by_alert(conn, org, scope, inc["id"])):
                return _join_alert(conn, org, same, inc, built)
            if created:
                repo.save_incident(conn, inc, "submitted", provenance={"origin": webhook.ORIGIN} | ({"severity": built["severity"]} if built["severity"] else {}), org_id=org, scope=scope)
                repo.add_audit(conn, org, inc["id"], "incident_submitted", f"Alert webhook: {built['received']} firing alert(s) grouped into {len(inc['alerts'])} line(s); {what}", actor="alertmanager")
                conn.commit()
        if created:
            alerts.opened(org, inc["id"], inc["title"], built["severity"], inc["alerts"])
        return JSONResponse({"created": created, "incidentId": inc["id"], "received": built["received"], "alerts": inc["alerts"], "telemetryItems": len(inc["telemetry"]), "skippedLines": built["skipped"]}, status_code=201 if created else 200)

    return await _in_thread(work)


CSV_COLUMNS = ["at", "incidentId", "action", "actor", "detail", "hypothesisIndex", "correction"]


def _csv_cell(v) -> str:
    s = "" if v is None else (json.dumps(v) if isinstance(v, dict) else str(v))
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s  # spreadsheet programs would run these as formulas


@app.get("/api/audit/export")
def export_audit(incidentId: str | None = None, format: str = "json", ctx: Ctx = Depends(require("read"))):
    """Downloads the audit trail of ONE incident (never the whole table: entries carry account emails)."""
    if not incidentId:
        return err(400, "incidentId is required")
    if format not in ("json", "csv"):
        return err(400, "format must be json or csv")
    with db.read() as conn:
        if not repo.get_incident(conn, ctx.org_id, incidentId):
            return err(404, "unknown incident")
        entries = repo.audit_for(conn, ctx.org_id, incidentId)
    name = "aegis-audit-" + "".join(c for c in incidentId if c.isalnum() or c in "-_")[:60]
    headers = {"Content-Disposition": f'attachment; filename="{name}.{format}"', "Cache-Control": "no-store"}
    if format == "json":
        return JSONResponse({"incidentId": incidentId, "entries": entries}, headers=headers)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_COLUMNS)
    w.writerows([[_csv_cell(e.get(k)) for k in CSV_COLUMNS] for e in entries])
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


def _state(conn, org_id: str, incident_id: str) -> tuple[list[dict], str]:
    entries = repo.audit_for(conn, org_id, incident_id)
    return entries, gate_state([e["action"] for e in entries])


@app.get("/api/decisions")
def get_decisions(incidentId: str | None = None, ctx: Ctx = Depends(require("read"))):
    if not incidentId:
        return {"entries": [], "state": None}
    with db.read() as conn:
        if not repo.get_incident(conn, ctx.org_id, incidentId):
            return err(404, "unknown incident")
        entries, state = _state(conn, ctx.org_id, incidentId)
    return {"entries": entries, "state": state}


HUMAN = {"confirm", "reject", "correct", "approve", "block", "acknowledge"}  # acknowledge: "I have seen this fault". It confirms no cause and unlocks nothing


@app.post("/api/decisions")
async def post_decision(request: Request, ctx: Ctx = Depends(require("read"))):
    b = await json_body.read(request)
    incident_id, action = str(b.get("incidentId")), b.get("action")
    if not isinstance(action, str) or action not in HUMAN:
        return err(400, "unknown action")
    ctx.check("remediation:approve" if action in ("approve", "block") else "diagnosis:review")
    correction = None
    if action == "correct":
        c = b.get("correction") or {}
        if not isinstance(c, dict):
            return err(400, "A correction needs a service and a cause.")
        svc, cause = str(c.get("service", "")).strip()[:80], str(c.get("cause", "")).strip()[:300]
        if not svc or not cause:
            return err(400, "A correction needs a service and a cause.")
        correction = {"service": svc, "cause": cause}
    given = str(b.get("title") or "")[:300]
    if any(type(b.get(k)) is int and not -(2**31) <= b[k] < 2**31 for k in ("hypothesisIndex", "observedIndex")):
        return err(400, "The number is out of range.")
    def work():
        title = given
        with db.connect() as conn:
            if not repo.get_incident(conn, ctx.org_id, incident_id):
                return err(404, "unknown incident")
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{ctx.org_id}|{incident_id}",))  # serialises decisions per company and incident
            earlier, before = _state(conn, ctx.org_id, incident_id)
            refusal = check_transition(before, action)
            if refusal:
                return err(409, refusal, state=before)
            idx = b.get("hypothesisIndex") if type(b.get("hypothesisIndex")) is int else None
            seen = b.get("observedIndex") if type(b.get("observedIndex")) is int else None
            found = repo.latest_findings(conn, ctx.org_id, incident_id) if action in ("confirm", "acknowledge") or b.get("investigationId") else None
            if b.get("investigationId") and (not found or str(b["investigationId"]) != found[2]):  # somebody investigated again while this page was open
                return err(409, "There is a newer investigation of this incident. Please load it before you decide.", state=before)
            refusal = check_target(action, found and found[:2], seen if action == "acknowledge" else idx)
            if refusal:
                return err(409, refusal, state=before)
            if action == "confirm":
                title = found[0][idx or 0]["title"][:300]  # what AEGIS named, not what the page says it named
            if action == "acknowledge":  # only a note in the log, never a decision about a diagnosis
                o = found[1][seen]
                entry = repo.add_audit(conn, ctx.org_id, incident_id, action, f"Observed fault acknowledged: {o['service']} {o['signal']}: {o['text']}. No root cause was confirmed.", actor=ctx.email)
                conn.commit()
                return {"entry": entry, "entries": [*earlier, entry], "state": before}
            detail = {
                "approve": f"Dry-run approved for: {title or 'diagnosis'} (nothing executed; no cluster credentials)",
                "block": f"Remediation blocked for: {title or 'diagnosis'}",
                "correct": f"Diagnosis corrected to {correction['service']}: {correction['cause']}" if correction else "",
                "confirm": f"Diagnosis confirmed: {title}",
                "reject": f"Diagnosis rejected: {title}",
            }[action]
            entry = repo.add_audit(conn, ctx.org_id, incident_id, action, detail, idx, correction, ctx.email)
            repo.add_decision(conn, ctx.org_id, incident_id, action, detail, idx, correction, ctx.email, found[2] if found else None)
            conn.commit()
        entries = [*earlier, entry]
        state = gate_state([e["action"] for e in entries])
        return {"entry": entry, "entries": entries, "state": state}

    return await _in_thread(work)


@app.post("/api/recovery")
async def post_recovery(request: Request, ctx: Ctx = Depends(require("remediation:approve"))):
    b = await json_body.read(request)
    service = str(b.get("service") or "").strip().lower()
    if not service:
        return err(400, "service is required")
    after_text = str(b.get("afterText") or "")
    if len([l for l in after_text.splitlines() if l.strip()]) > LIMITS["lines"]:
        return err(400, f"At most {LIMITS['lines']} telemetry lines.")
    parsed = parse_telemetry_text(after_text)[0]
    if endless(parsed):
        return err(400, TOO_LARGE)
    def work():
        with db.connect() as conn:
            incident = repo.get_incident(conn, ctx.org_id, str(b.get("incidentId")))
            if not incident:
                return err(404, "unknown incident")
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{ctx.org_id}|{incident['id']}",))
            _, state = _state(conn, ctx.org_id, incident["id"])
            refusal = check_transition(state, "recovery_check")
            if refusal:
                return err(409, refusal, state=state)
            after = redact_items(parsed)
            report = compare_recovery(redact_items(incident["telemetry"]), after, service)
            entry = repo.add_audit(conn, ctx.org_id, incident["id"], "recovery_check", f"Recovery check on {report['service']}: {report['verdict']}. {report['reason']}", actor=ctx.email)
            conn.commit()
        return {"report": report, "entry": entry}

    return await _in_thread(work)


@app.get("/api/evaluate")
def get_evaluation(ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        return {"results": ev.latest_eval(conn)}


@app.post("/api/evaluate")
def run_evaluation(fixtures: str | None = None, ctx: Ctx = Depends(require("investigate"))):
    """Runs AEGIS and the raw-log baseline on collected incidents with ground truth (fixtures only with ?fixtures=1, as a labelled smoke test)."""
    if guard.is_public():
        return err(403, "Running the evaluation is disabled on the public demo (it makes many model calls). Run it locally: see docs/EVALUATION.md.")
    with db.connect() as conn:
        try:
            res = ev.run_benchmark(conn, include_fixtures=fixtures == "1")
        except ModelIdentityError as e:
            return err(409, str(e), stopped=ev.stopped_report(e))
        if res["scored"] == 0:
            return err(400, "No scorable incidents. Run the fault harness first (harness/README.md), or use ?fixtures=1 for a labelled smoke test.")
        ev.save_eval(conn, res)
        conn.commit()
    return {"results": res}
