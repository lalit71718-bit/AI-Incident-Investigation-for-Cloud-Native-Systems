from __future__ import annotations

import csv
import io
import json
import os
import queue
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from . import auth, auth_routes, config, db, guard, platform_status, repo, webhook
from .core import (
    LIMITS, check_transition, compare_recovery, gate_state, parse_telemetry_text, redact, redact_items, validate_intake,
)
from .depmap import build_map
from .investigate import investigate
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
    yield
    db.close_pools()


WEBHOOK_PATH = "/api/webhooks/alertmanager"

app = FastAPI(title="AEGIS backend", lifespan=lifespan)
app.include_router(auth_routes.router)


def _lookup_user(token: str):
    if user := auth.cached_user(token):
        return user
    with db.read() as conn:
        return auth.remember_user(token, auth.user_for_token(conn, token))


@app.middleware("http")
async def session_gate(request: Request, call_next):
    """Resolves the signed-in user for every API call; when login is required, refuses API calls without a valid session."""
    path = request.url.path
    user = None
    if path.startswith("/api/") and (token := auth.request_token(request)):
        user = await _in_thread(lambda: _lookup_user(token))
    request.state.user = user
    # The webhook is called by a machine: it has no session and checks its own bearer token.
    if auth.required() and path.startswith("/api/") and path not in auth.OPEN_PATHS and path != WEBHOOK_PATH and request.method != "OPTIONS" and not user:
        return JSONResponse({"error": "Sign in required"}, status_code=401)
    return await call_next(request)


def actor_of(request: Request) -> str | None:
    u = getattr(request.state, "user", None)
    return u["email"] if u else None


@app.middleware("http")
async def limit_body(request: Request, call_next):
    if request.method == "POST":
        try:
            size = int(request.headers.get("content-length") or 0)
        except ValueError:
            size = 0
        if size > guard.max_body_bytes():
            return JSONResponse({"error": f"request too large (max {guard.max_body_bytes()} bytes)"}, status_code=413)
    return await call_next(request)


def too_many(wait: int):
    return JSONResponse({"error": f"Too many requests. Try again in {wait} seconds."}, status_code=429, headers={"Retry-After": str(wait)})


def err(status: int, message: str, **extra):
    return JSONResponse({"error": message, **extra}, status_code=status)


def public_result(result: dict, incident: dict, investigation_id: str) -> dict:
    # Only redacted telemetry ever leaves the server; ground truth never does.
    telemetry = redact_items(incident["telemetry"])
    return {**result, "investigationId": investigation_id, "source": incident["source"], "telemetry": telemetry, "serviceMap": build_map(telemetry, incident.get("dependencies"))}


def _run_and_store(incident: dict, on_step=None, actor: str | None = None) -> dict:
    allow = True
    if guard.is_public() and config.gemini_key():
        with db.read() as conn:
            allow = repo.gemini_attempts_today(conn) < guard.daily_gemini_cap()
    result = investigate(incident, on_step, allow_gemini=allow)
    with db.connect() as conn:
        inv_id = repo.save_investigation(conn, incident["id"], result)
        repo.add_audit(conn, incident["id"], "investigation_run", f"Investigation run ({result.get('model') if result['mode'].startswith('gemini') else 'offline rules'}); {len(result['hypotheses'])} hypotheses; retries {result.get('retries', 0)}", actor=actor)
        conn.commit()
    return public_result(result, incident, inv_id)


@app.get("/api/health")
def health():
    """Only says that the process is up. It is called every few seconds, so it must not keep the database awake;
    start-up already fails when the database is unreachable."""
    return {"ok": True}


@app.get("/api/stats")
def stats():
    with db.read() as conn:
        return repo.run_stats(conn)


@app.get("/api/platform")
def platform():
    with db.read() as conn:
        return platform_status.build(conn)


@app.get("/api/investigate")
def list_incidents():
    with db.read() as conn:
        return {"incidents": repo.list_incidents(conn), "geminiConfigured": bool(config.gemini_key()), "backend": "fastapi"}


@app.post("/api/investigate")
async def run_investigation(request: Request, stream: str | None = None):
    if wait := guard.check_rate(request, "investigate", *guard.investigate_limits()):
        return too_many(wait)
    try:
        body = await request.json()
    except ValueError:
        return err(400, "invalid JSON")
    wanted = str(body.get("incidentId", ""))

    def load():
        with db.read() as conn:
            return repo.get_incident(conn, wanted)

    incident = await _in_thread(load)  # never wait for the database on the event loop: it would freeze every other visitor
    if not incident:
        return err(404, "unknown incident")
    if stream != "1":
        return await _in_thread(lambda: _run_and_store(incident, None, actor_of(request)))

    q: queue.Queue = queue.Queue()
    who = actor_of(request)

    def work():
        try:
            q.put({"type": "result", "result": _run_and_store(incident, lambda s: q.put({"type": "step", **s}), who)})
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
async def submit_incident(request: Request):
    if wait := guard.check_rate(request, "submit", *guard.submit_limits()):
        return too_many(wait)
    try:
        body = await request.json()
    except ValueError:
        return err(400, "invalid JSON")
    v = validate_intake(body.get("title"), body.get("alerts"), body.get("telemetryText"), body.get("window"))
    if not v["ok"]:
        return err(400, v["error"])
    inc = {"id": f"sub-{uuid.uuid4().hex[:8]}", "title": redact(v["title"]), "window": v["window"], "alerts": [redact(a) for a in v["alerts"]], "telemetry": v["telemetry"], "note": "Submitted by a user through the intake form; no ground truth."}
    def work():
        with db.connect() as conn:
            repo.save_incident(conn, inc, "submitted", provenance={"origin": "user-submitted through the intake form"})
            repo.add_audit(conn, inc["id"], "incident_submitted", f"Alert submitted: {inc['title']} ({len(inc['telemetry'])} telemetry items)", actor=actor_of(request))
            conn.commit()
        return {
            "incident": {"id": inc["id"], "title": inc["title"], "window": inc["window"], "alerts": inc["alerts"], "source": "submitted"},
            "parsedItems": len(inc["telemetry"]),
            "skippedLines": v["skipped"],
            "warning": "No telemetry parsed: the investigation will have nothing to cite." if not inc["telemetry"] else None,
        }

    return await _in_thread(work)


@app.post(WEBHOOK_PATH)
async def alertmanager_webhook(request: Request):
    """Turns one Alertmanager notification (a group of alerts) into one incident. Nothing is investigated or changed automatically."""
    if not webhook.token():
        return err(404, "The alert webhook is not enabled (set AEGIS_WEBHOOK_TOKEN).")
    if wait := guard.check_rate(request, "webhook", *guard.submit_limits(), always=True):
        return too_many(wait)
    if not webhook.authorised(request.headers.get("authorization", "")):
        return err(401, "bad webhook token")
    try:
        body = await request.json()
    except ValueError:
        return err(400, "invalid JSON")
    built = webhook.build_incident(body)
    if not built["ok"]:
        return err(400, built["error"])
    inc = built["incident"]
    if not inc:
        return {"created": False, "incidentId": None, "reason": "no firing alerts in this notification"}
    def work():
        with db.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (inc["id"],))  # two resends must not both insert
            created = not repo.get_incident(conn, inc["id"])
            if created:
                repo.save_incident(conn, inc, "submitted", provenance={"origin": "Alertmanager webhook"})
                repo.add_audit(conn, inc["id"], "incident_submitted", f"Alert webhook: {built['received']} firing alert(s) grouped into {len(inc['alerts'])} line(s); {len(inc['telemetry'])} telemetry items", actor="alertmanager webhook")
                conn.commit()
        return JSONResponse({"created": created, "incidentId": inc["id"], "received": built["received"], "alerts": inc["alerts"], "telemetryItems": len(inc["telemetry"]), "skippedLines": built["skipped"]}, status_code=201 if created else 200)

    return await _in_thread(work)


CSV_COLUMNS = ["at", "incidentId", "action", "actor", "detail", "hypothesisIndex", "correction"]


def _csv_cell(v) -> str:
    s = "" if v is None else (json.dumps(v) if isinstance(v, dict) else str(v))
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s  # spreadsheet programs would run these as formulas


@app.get("/api/audit/export")
def export_audit(incidentId: str | None = None, format: str = "json"):
    """Downloads the audit trail of ONE incident (never the whole table: entries carry account emails)."""
    if not incidentId:
        return err(400, "incidentId is required")
    if format not in ("json", "csv"):
        return err(400, "format must be json or csv")
    with db.read() as conn:
        if not repo.get_incident(conn, incidentId):
            return err(404, "unknown incident")
        entries = repo.audit_for(conn, incidentId)
    name = "aegis-audit-" + "".join(c for c in incidentId if c.isalnum() or c in "-_")[:60]
    headers = {"Content-Disposition": f'attachment; filename="{name}.{format}"', "Cache-Control": "no-store"}
    if format == "json":
        return JSONResponse({"incidentId": incidentId, "entries": entries}, headers=headers)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(CSV_COLUMNS)
    w.writerows([[_csv_cell(e.get(k)) for k in CSV_COLUMNS] for e in entries])
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


def _state(conn, incident_id: str) -> tuple[list[dict], str]:
    entries = repo.audit_for(conn, incident_id)
    return entries, gate_state([e["action"] for e in entries])


@app.get("/api/decisions")
def get_decisions(incidentId: str | None = None):
    if not incidentId:
        return {"entries": [], "state": None}
    with db.read() as conn:
        entries, state = _state(conn, incidentId)
    return {"entries": entries, "state": state}


HUMAN = {"confirm", "reject", "correct", "approve", "block"}


@app.post("/api/decisions")
async def post_decision(request: Request):
    try:
        b = await request.json()
    except ValueError:
        return err(400, "invalid JSON")
    incident_id, action = b.get("incidentId"), b.get("action")
    if action not in HUMAN:
        return err(400, "unknown action")
    correction = None
    if action == "correct":
        c = b.get("correction") or {}
        svc, cause = str(c.get("service", "")).strip()[:80], str(c.get("cause", "")).strip()[:300]
        if not svc or not cause:
            return err(400, "A correction needs a service and a cause.")
        correction = {"service": svc, "cause": cause}
    title = str(b.get("title") or "")[:300]
    def work():
        with db.connect() as conn:
            if not repo.get_incident(conn, str(incident_id)):
                return err(404, "unknown incident")
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (incident_id,))  # serialises decisions per incident
            earlier, before = _state(conn, incident_id)
            refusal = check_transition(before, action)
            if refusal:
                return err(409, refusal, state=before)
            detail = {
                "approve": f"Dry-run approved for: {title or 'diagnosis'} (nothing executed; no cluster credentials)",
                "block": f"Remediation blocked for: {title or 'diagnosis'}",
                "correct": f"Diagnosis corrected to {correction['service']}: {correction['cause']}" if correction else "",
                "confirm": f"Diagnosis confirmed: {title}",
                "reject": f"Diagnosis rejected: {title}",
            }[action]
            idx = b.get("hypothesisIndex") if isinstance(b.get("hypothesisIndex"), int) else None
            entry = repo.add_audit(conn, incident_id, action, detail, idx, correction, actor_of(request))
            repo.add_decision(conn, incident_id, action, detail, idx, correction, actor_of(request))
            conn.commit()
        entries = [*earlier, entry]
        state = gate_state([e["action"] for e in entries])
        return {"entry": entry, "entries": entries, "state": state}

    return await _in_thread(work)


@app.post("/api/recovery")
async def post_recovery(request: Request):
    try:
        b = await request.json()
    except ValueError:
        return err(400, "invalid JSON")
    service = str(b.get("service") or "").strip().lower()
    if not service:
        return err(400, "service is required")
    after_text = str(b.get("afterText") or "")
    if len([l for l in after_text.splitlines() if l.strip()]) > LIMITS["lines"]:
        return err(400, f"At most {LIMITS['lines']} telemetry lines.")
    def work():
        with db.connect() as conn:
            incident = repo.get_incident(conn, str(b.get("incidentId")))
            if not incident:
                return err(404, "unknown incident")
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (incident["id"],))
            _, state = _state(conn, incident["id"])
            refusal = check_transition(state, "recovery_check")
            if refusal:
                return err(409, refusal, state=state)
            after = redact_items(parse_telemetry_text(after_text)[0])
            report = compare_recovery(redact_items(incident["telemetry"]), after, service)
            entry = repo.add_audit(conn, incident["id"], "recovery_check", f"Recovery check on {report['service']}: {report['verdict']}. {report['reason']}", actor=actor_of(request))
            conn.commit()
        return {"report": report, "entry": entry}

    return await _in_thread(work)


@app.get("/api/evaluate")
def get_evaluation():
    with db.read() as conn:
        return {"results": ev.latest_eval(conn)}


@app.post("/api/evaluate")
def run_evaluation(fixtures: str | None = None):
    """Runs AEGIS and the raw-log baseline on collected incidents with ground truth (fixtures only with ?fixtures=1, as a labelled smoke test)."""
    if guard.is_public():
        return err(403, "Running the evaluation is disabled on the public demo (it makes many model calls). Run it locally: see docs/EVALUATION.md.")
    with db.connect() as conn:
        res = ev.run_eval(conn, include_fixtures=fixtures == "1")
        if res["scored"] == 0:
            return err(400, "No scorable incidents. Run the fault harness first (harness/README.md), or use ?fixtures=1 for a labelled smoke test.")
        ev.save_eval(conn, res)
        conn.commit()
    return {"results": res}
