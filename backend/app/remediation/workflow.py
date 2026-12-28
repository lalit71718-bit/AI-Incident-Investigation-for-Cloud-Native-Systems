"""Request, approval, dry run, execution and recovery check of one action. Every rule about who may do what, and when, is here; migration 012 repeats the
ones that must never fail inside the database.

Each step is one transaction with its audit entry, under the same lock as the decisions about a diagnosis. A refused step leaves an audit entry too: remediation_routes.py
sees every refusal, also the ones before a step begins, and hands it to refused()."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.types.json import Jsonb

from .. import db, repo
from ..core import gate_state
from ..intelligence import retrieval, snapshots
from ..intelligence.errors import RunError
from ..tenancy import PERMISSIONS, AccessError, Ctx
from . import executor, recommend, verify
from .registry import ACTIONS

log = logging.getLogger("aegis.remediation")

APPROVAL = timedelta(minutes=60)     # an approval that nobody used ends
DRY_RUN = timedelta(minutes=15)      # so old the last passed dry run may be
GRACE = timedelta(seconds=30)        # after the deadline, before a run without an answer counts as unknown
RUNS_PER_HOUR, CHECKS = 30, 10       # per company; recovery checks of one execution
OPEN = ("pending", "approved", "executing")
DECISIONS = ("approve", "reject", "cancel")
EVIDENCE = 20

STATE_WORDS = {"pending": "Pending approval", "approved": "Approved", "rejected": "Rejected", "executing": "Execution in progress", "completed": "Completed", "failed": "Failed", "cancelled": "Cancelled"}


def _no(code: str, message: str, status: int = 409, **extra) -> RunError:
    return RunError(status, code, message, **extra)


def _person(ctx: Ctx) -> None:
    if not ctx.user_id or not ctx.email:
        raise _no("sign_in", "Sign in first. Every step of a remediation is recorded with the person who did it.", 403)


def _lock(conn, ctx: Ctx, incident_id: str) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{ctx.org_id}|{incident_id}",))  # the same lock as for decisions in main.py


def _words(value, what: str) -> str:
    text = " ".join(str(value or "").split())
    if not 3 <= len(text) <= 500:
        raise _no("reason", f"{what} must have 3 to 500 characters.", 400)
    return text


# ---------- reading ----------

def _iso(t: datetime | None) -> str | None:
    return t.isoformat() if t else None


def _run(r: dict) -> dict:
    return {"id": str(r["id"]), "kind": r["kind"], "simulation": r["kind"] == "dry-run", "state": r["state"], "operator": r["operator"], "startedAt": _iso(r["started_at"]), "deadlineAt": _iso(r["deadline_at"]), "endedAt": _iso(r["ended_at"]), "result": r["result"], "error": r["error"]}


def _touched(run: dict) -> bool:
    """Did the execution reach the service, or could it have? Only then there is something to watch."""
    return run["state"] in ("succeeded", "timed-out", "unknown") or run["state"] == "failed" and run["result"].get("attempted") is True


def _check(r: dict) -> dict:
    ok = hashlib.sha256(r["content"].encode()).hexdigest() == r["sha256"]
    return {"id": str(r["id"]), "verdict": r["verdict"] if ok else None, "checkedBy": r["checked_by"], "at": _iso(r["created_at"]), "sha256": r["sha256"], "checksumOk": ok, "content": json.loads(r["content"]) if ok else None}


def _request(r: dict, runs: list[dict], checks: list[dict], now: datetime) -> dict:
    dry, real = [x for x in runs if x["kind"] == "dry-run"], next((x for x in runs if x["kind"] == "execution"), None)
    execution = _run(real) if real else None
    if real and real["ended_at"]:
        w = verify.after_window(real["ended_at"], _window(r["action_id"]))
        execution |= {"watch": w.public() | {"checkFrom": (w.end + verify.ARRIVAL).isoformat()}, "canBeChecked": _touched(_run(real))}
    return {
        "id": str(r["id"]), "investigationId": str(r["investigation_id"]), "hypothesisIndex": r["hypothesis_index"], "action": r["action_id"], "target": r["target"], "environment": r["environment"], "risk": r["risk"],
        "recommendation": json.loads(r["recommendation"]), "recommendationSha256": r["recommendation_sha256"], "state": r["state"], "stateLabel": STATE_WORDS[r["state"]], "revision": r["revision"],
        "requestedBy": r["requested_by"], "requestedAt": _iso(r["requested_at"]), "decidedBy": r["decided_by"], "decidedAt": _iso(r["decided_at"]), "decisionReason": r["decision_reason"], "selfApproved": r["decided_by_id"] is not None and r["decided_by_id"] == r["requested_by_id"],
        "approvalExpiresAt": _iso(r["approval_expires_at"]), "approvalExpired": r["state"] == "approved" and r["approval_expires_at"] <= now,
        "cancelledBy": r["cancelled_by"], "cancelledAt": _iso(r["cancelled_at"]), "cancelReason": r["cancel_reason"],
        "dryRuns": [_run(x) for x in dry], "execution": execution, "verifications": [_check(x) for x in checks],
    }


def _load(conn, org_id: str, incident_id: str, request_id: str | None = None) -> list[dict]:
    more, args = (" AND id=%s", (org_id, incident_id, request_id)) if request_id else ("", (org_id, incident_id))
    rows = conn.execute(f"SELECT * FROM remediation_requests WHERE org_id=%s AND incident_id=%s{more} ORDER BY requested_at DESC, id LIMIT 50", args).fetchall()
    ids = [r["id"] for r in rows]
    runs = conn.execute("SELECT * FROM remediation_runs WHERE org_id=%s AND request_id = ANY(%s) ORDER BY started_at, id", (org_id, ids)).fetchall()
    checks = conn.execute("SELECT * FROM remediation_verifications WHERE org_id=%s AND request_id = ANY(%s) ORDER BY created_at, id", (org_id, ids)).fetchall()
    now = datetime.now(timezone.utc)
    return [_request(r, [x for x in runs if x["request_id"] == r["id"]], [x for x in checks if x["request_id"] == r["id"]], now) for r in rows]


def one(conn, org_id: str, incident_id: str, request_id: str) -> dict:
    got = _load(conn, org_id, incident_id, request_id)
    if not got:
        raise _no("not_found", "Not found.", 404)
    return got[0]


def _basis(conn, org_id: str, incident_id: str) -> dict:
    """The newest investigation with its saved evidence, and what a person decided about it."""
    entries = repo.audit_for(conn, org_id, incident_id)
    actions = [e["action"] for e in entries]
    state = gate_state(actions)
    since = entries[len(actions) - actions[::-1].index("investigation_run"):] if "investigation_run" in actions else []
    confirm = next((e for e in reversed(since) if e["action"] in ("confirm", "correct", "reject")), None)
    index = (confirm["hypothesisIndex"] or 0) if confirm and confirm["action"] == "confirm" and state in ("confirmed", "approved") else None
    found = repo.latest_findings(conn, org_id, incident_id)
    shot = snapshots.load(conn, org_id, incident_id, found[2]) if found else None
    return {"investigationId": found[2] if found else None, "state": state, "confirmedIndex": index, "confirmedBy": confirm["actor"] if index is not None else None, "confirmedAt": confirm["at"] if index is not None else None,
            "content": shot["content"] if shot and shot["checksumOk"] else None, "damaged": bool(shot and not shot["checksumOk"])}


def _why_not_yet(b: dict) -> str | None:
    """What has to happen before an action can be requested."""
    if b["damaged"]:
        return "The checksum of the saved evidence is wrong, so nothing is recommended from it. Run the investigation again."
    if not b["content"]:
        return "Run an investigation of stored telemetry first."
    if b["state"] == "corrected":
        return "A person entered another cause than AEGIS found. AEGIS has no evidence for that cause, so it recommends no action for it."
    if b["state"] == "rejected":
        return "A person rejected the diagnosis, so no action can be requested for it."
    if b["state"] == "blocked":
        return "A person blocked actions for this diagnosis."
    if b["confirmedIndex"] is None:
        return "A person has to confirm the cause first."
    return None


def overview(ctx: Ctx, incident: dict) -> dict:
    settle(ctx.org_id)
    with db.read() as conn:
        b = _basis(conn, ctx.org_id, incident["id"])
        requests = _load(conn, ctx.org_id, incident["id"])
    rec = recommend.build(b["content"]) if b["content"] else {"version": recommend.VERSION, "recommendations": [], "insufficient": None}
    s = incident["scope"]
    shop, reason = executor.connected(ctx.org_id, s["environment"], s["source"])
    return {"incidentId": incident["id"], "investigationId": b["investigationId"], "diagnosis": b["state"], "confirmedIndex": b["confirmedIndex"], "blockedBy": _why_not_yet(b), **rec,
            "executor": {"connected": shop is not None, "reason": reason, "environment": s["environment"]}, "requests": requests, "actions": [a.public() for a in ACTIONS.values()],
            "rules": {"approvalMinutes": int(APPROVAL.total_seconds() // 60), "dryRunMinutes": int(DRY_RUN.total_seconds() // 60)}}


def history(ctx: Ctx) -> dict:
    """The newest dry runs and executions of the company, over all incidents."""
    settle(ctx.org_id)
    with db.read() as conn:
        rows = conn.execute(
            """SELECT r.*, q.action_id, q.target, q.risk, q.state AS request_state, q.investigation_id, q.decided_by, q.decided_at, i.title,
                      (SELECT v.verdict FROM remediation_verifications v WHERE v.run_id=r.id ORDER BY v.created_at DESC, v.id LIMIT 1) AS verdict
               FROM remediation_runs r JOIN remediation_requests q ON q.id=r.request_id AND q.org_id=r.org_id JOIN incidents i ON i.id=r.incident_id AND i.org_id=r.org_id
               WHERE r.org_id=%s ORDER BY r.started_at DESC, r.id LIMIT 100""", (ctx.org_id,)).fetchall()
    return {"runs": [{**{k: v for k, v in _run(r).items() if k != "result"}, "requestId": str(r["request_id"]), "incidentId": r["incident_id"], "incidentTitle": r["title"], "investigationId": str(r["investigation_id"]), "environment": r["environment"], "action": r["action_id"],
                      "target": r["target"], "risk": r["risk"], "requestState": r["request_state"], "approvedBy": r["decided_by"] if r["request_state"] != "rejected" else None, "verification": r["verdict"]} for r in rows]}


# ---------- request and decision ----------

def _step(step):
    """What comes before every step: the person is known, and an execution that lost its server does not block anything any more."""
    def inner(ctx: Ctx, incident: dict, *a, **k):
        _person(ctx)
        settle(ctx.org_id)
        return step(ctx, incident, *a, **k)
    return inner


def refused(ctx: Ctx, step: str, incident_id: str, e: RunError | AccessError, request_id: str | None = None, decision=None) -> None:
    """Writes a refused attempt to the audit log of the person's own company: who, what, when and why. The step itself was rolled back or never began.

    What the person sent is not repeated: an incident or a request is named only if this company has it, so nothing about other companies gets into the log."""
    try:
        with db.connect() as conn:
            known = conn.execute("SELECT 1 AS x FROM incidents WHERE org_id=%s AND id=%s", (ctx.org_id, incident_id.replace("\x00", ""))).fetchone()
            mine = known and request_id and conn.execute("SELECT 1 AS x FROM remediation_requests WHERE org_id=%s AND incident_id=%s AND id=%s", (ctx.org_id, incident_id, request_id)).fetchone()
            facts = [f"code {e.code}", f"role {ctx.role}", *([f"decision {decision}"] if decision in DECISIONS else []), *([f"request {request_id}"] if mine else []), *([] if known else ["no such incident in this company"])]
            repo.add_audit(conn, ctx.org_id, incident_id if known else None, "remediation_refused", f"{step} refused: {e.message} ({', '.join(facts)})", actor=ctx.email or "not signed in")
    except psycopg.Error as x:  # the attempt stays refused
        log.error("the audit entry of a refused remediation step could not be written: %s", type(x).__name__)


def _fresh(conn, ctx: Ctx, incident_id: str, r: dict) -> None:
    """The evidence behind the request is still the newest, and the person's confirmation still stands."""
    b = _basis(conn, ctx.org_id, incident_id)
    if b["investigationId"] != str(r["investigation_id"]):
        raise _no("outdated", "There is a newer investigation of this incident. Cancel this request and start from the new result.")
    if reason := _why_not_yet(b):
        raise _no("not_confirmed", reason)
    if b["confirmedIndex"] != r["hypothesis_index"]:
        raise _no("not_confirmed", "The confirmed cause is another one than the cause of this request.")


def _change(conn, ctx: Ctx, incident_id: str, request_id: str, revision) -> dict:
    _lock(conn, ctx, incident_id)
    r = conn.execute("SELECT * FROM remediation_requests WHERE org_id=%s AND incident_id=%s AND id=%s FOR UPDATE", (ctx.org_id, incident_id, request_id)).fetchone()
    if not r:
        raise _no("not_found", "Not found.", 404)
    if type(revision) is not int or r["revision"] != revision:
        raise _no("changed", f"Somebody changed this request meanwhile. It is now: {STATE_WORDS[r['state']]}. Please look at it again.")
    return r


def _cancel(conn, r: dict, who: str, why: str) -> None:
    conn.execute("UPDATE remediation_requests SET state='cancelled', revision=revision+1, cancelled_by=%s, cancelled_at=now(), cancel_reason=%s WHERE id=%s AND org_id=%s", (who, why, r["id"], r["org_id"]))


@_step
def request(ctx: Ctx, incident: dict, body: dict) -> dict:
    """The page names the recommendation by its checksum, so that a person asks for exactly what they saw."""
    rid = str(uuid.uuid4())
    with db.connect() as conn:
        _lock(conn, ctx, incident["id"])
        b = _basis(conn, ctx.org_id, incident["id"])
        if reason := _why_not_yet(b):
            raise _no("not_confirmed", reason)
        item = next((x for x in recommend.build(b["content"])["recommendations"] if x["sha256"] == body.get("recommendationSha256")), None)
        if not item:
            raise _no("unknown_recommendation", "The newest investigation has no such recommendation. Please load the page again.")
        if item["hypothesisIndex"] != b["confirmedIndex"]:
            raise _no("not_confirmed", "This recommendation is for another cause than the one that was confirmed.")
        for r in conn.execute("SELECT * FROM remediation_requests WHERE org_id=%s AND incident_id=%s AND action_id=%s AND target=%s AND state = ANY(%s)", (ctx.org_id, incident["id"], item["action"]["id"], item["target"], list(OPEN))).fetchall():
            if r["state"] == "approved" and r["approval_expires_at"] <= datetime.now(timezone.utc) or r["state"] != "executing" and str(r["investigation_id"]) != b["investigationId"]:
                _cancel(conn, r, "AEGIS", "Replaced: the approval had ended or there is a newer investigation.")
                repo.add_audit(conn, ctx.org_id, incident["id"], "remediation_cancelled", f"Request {r['id']} ended: replaced by a new one, because its approval had ended or there is a newer investigation", actor=ctx.email)
            else:
                raise _no("already_open", f"This action is already requested for this incident: {STATE_WORDS[r['state']]}.")
        text = snapshots.canonical(item)
        conn.execute(
            """INSERT INTO remediation_requests (id,org_id,incident_id,investigation_id,hypothesis_index,action_id,target,environment,risk,recommendation,recommendation_sha256,requested_by,requested_by_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,encode(sha256(convert_to(%s,'UTF8')),'hex'),%s,%s)""",
            (rid, ctx.org_id, incident["id"], b["investigationId"], item["hypothesisIndex"], item["action"]["id"], item["target"], item["environment"], item["risk"]["level"], text, text, ctx.email, ctx.user_id))
        repo.add_audit(conn, ctx.org_id, incident["id"], "remediation_requested", f"Approval requested: {item['action']['name']}, target {item['target']}, environment {item['environment']}, risk {item['risk']['level']}; request {rid}, investigation {b['investigationId']}, evidence {', '.join(item['evidence'][:10])}", item["hypothesisIndex"], actor=ctx.email)
        return one(conn, ctx.org_id, incident["id"], rid)


@_step
def decide(ctx: Ctx, incident: dict, request_id: str, decision: str, reason, revision) -> dict:
    if decision not in DECISIONS:
        raise _no("decision", "Unknown decision.", 400)
    why = _words(reason, "The reason")
    with db.connect() as conn:
        r = _change(conn, ctx, incident["id"], request_id, revision)
        if decision != "cancel" or r["requested_by_id"] != uuid.UUID(ctx.user_id):  # people may take back their own request
            ctx.check("remediation:approve")
        if r["state"] not in (("pending", "approved") if decision == "cancel" else ("pending",)):
            raise _no("wrong_state", f"This is not possible any more. The request is: {STATE_WORDS[r['state']]}.")
        name = f"{r['action_id']}, target {r['target']}, environment {r['environment']}, request {r['id']}, investigation {r['investigation_id']}"
        if decision == "cancel":
            _cancel(conn, r, ctx.email, why)
            repo.add_audit(conn, ctx.org_id, incident["id"], "remediation_cancelled", f"Request cancelled: {name}. Reason: {why}", r["hypothesis_index"], actor=ctx.email)
        else:
            if decision == "approve":
                _fresh(conn, ctx, incident["id"], r)
            conn.execute("UPDATE remediation_requests SET state=%s, revision=revision+1, decided_by=%s, decided_by_id=%s, decided_at=now(), decision_reason=%s, approval_expires_at=CASE WHEN %s THEN now() + %s ELSE NULL END WHERE id=%s AND org_id=%s",
                         ("approved" if decision == "approve" else "rejected", ctx.email, ctx.user_id, why, decision == "approve", APPROVAL, r["id"], ctx.org_id))
            repo.add_audit(conn, ctx.org_id, incident["id"], "remediation_approved" if decision == "approve" else "remediation_rejected",
                           f"{'Approved' if decision == 'approve' else 'Rejected'}: {name}, risk {r['risk']}. Reason: {why}" + (". Nothing was executed yet" if decision == "approve" else ""), r["hypothesis_index"], actor=ctx.email)
        return one(conn, ctx.org_id, incident["id"], request_id)


# ---------- conditions, dry run, execution ----------

def _busy(conn, org_id: str, environment: str) -> str | None:
    """Why another change would be too much now. Two changes shortly after each other make the effect of both impossible to judge."""
    last = conn.execute("""SELECT x.ended_at, q.action_id FROM remediation_runs x JOIN remediation_requests q ON q.id=x.request_id AND q.org_id=x.org_id
                           WHERE x.org_id=%s AND x.environment=%s AND x.kind='execution' AND (x.state<>'failed' OR x.result->>'attempted'='true') ORDER BY x.started_at DESC LIMIT 1""", (org_id, environment)).fetchone()
    if not last:
        return None
    if not last["ended_at"]:
        return "Another execution is running in this environment."
    until = verify.after_window(last["ended_at"], _window(last["action_id"])).end
    return f"The last execution is still being watched, until {until:%H:%M:%S} UTC. A second change now would make its effect impossible to judge." if until > datetime.now(timezone.utc) else None


def _window(action_id: str) -> int:
    return ACTIONS[action_id].window_s if action_id in ACTIONS else 300


def _conditions(ctx: Ctx, incident: dict, r: dict) -> tuple[list[dict], executor.Shop | None]:
    """Everything that must be true right before an action. Only reads: the database, the telemetry and the state of the shop's services."""
    out: list[dict] = []
    def add(name: str, text: str, ok: bool, detail: str, **more) -> None:
        out.append({"id": name, "text": text, "ok": bool(ok), "detail": detail} | more)

    action, item = ACTIONS.get(r["action_id"]), json.loads(r["recommendation"])
    with db.read() as conn:
        content = None
        try:
            _fresh(conn, ctx, incident["id"], r)
            content = _basis(conn, ctx.org_id, incident["id"])["content"]
            add("cause", "A person confirmed the cause, and it comes from the newest investigation", True, item["cause"]["title"])
        except RunError as e:
            add("cause", "A person confirmed the cause, and it comes from the newest investigation", False, e.message)
        busy = _busy(conn, ctx.org_id, r["environment"])
    allowed = action is not None and action.fits(r["target"])
    can = allowed and action.operation is not None and item["executable"]
    add("allowlist", "The action is on the list of actions that AEGIS may execute", can, f"{action.name}, operation \"{action.operation}\"" if can else item["whyNotExecutable"] or "This action is not on the list any more.")
    shop, reason = executor.connected(ctx.org_id, r["environment"], incident["scope"]["source"])
    state = None
    if shop:
        try:
            state = shop.status().get(r["target"])
            reason = f"{r['target']} is {state['state']}, started {state['startedAt'] or 'at an unknown time'}" if state else f"The test shop has no service {r['target']}."
        except executor.Failed as e:
            reason = str(e)
    add("target", "The isolated test shop is connected and knows the target", state is not None, reason)
    if can and (commit := _commit(item)):
        runs = (state or {}).get("commit") or ""
        add("version", "The version that is to be taken back still runs", runs == commit, f"Version {state['version']}, commit {runs[:12]}, is running" if runs == commit else f"Commit {runs[:12]} is running, not {commit[:12]}" if runs else "The agent does not know which version is running")
    if content:
        services, now = _services(item), datetime.now(timezone.utc)
        try:
            usual = verify.read(ctx.org_id, r["environment"], incident["scope"]["source"], verify.usual_window(content))
            w = verify.before_window(incident["scope"]["startedAt"], now)
            seen, any_data = verify.still_there(usual, verify.read(ctx.org_id, r["environment"], incident["scope"]["source"], w), services)
            add("trouble", "The telemetry of the last minutes still shows the trouble", seen, "; ".join(f"{x['service']}: {x['text']}" for x in seen[:4]) or ("The last minutes look normal, so there is nothing to repair now." if any_data else "There is no telemetry of the last minutes, so the present state is not known."),
                window=w.public(), signals=seen)
        except RunError as e:
            add("trouble", "The telemetry of the last minutes still shows the trouble", False, e.message)
    add("alone", "No other change runs in this environment, and the last one has been watched to its end", not busy, busy or "No other change is running or being watched")
    return out, shop


def _commit(item: dict) -> str | None:
    """The commit that this recommendation wants to take back; None for every other action."""
    return (item.get("release") or {}).get("commit") if item["action"]["id"] == "rollback-release" else None


def _services(item: dict) -> list[str]:
    return list(dict.fromkeys([item["target"], *(a["service"] for a in item["affected"])]))[:20]


def _room(conn, ctx: Ctx) -> None:
    if conn.execute("SELECT count(*) AS n FROM remediation_runs WHERE org_id=%s AND started_at > now() - interval '1 hour'", (ctx.org_id,)).fetchone()["n"] >= RUNS_PER_HOUR:
        raise _no("too_many", f"Your company can do {RUNS_PER_HOUR} dry runs and executions per hour. Please try again later.", 429)


def _row(ctx: Ctx, incident: dict, request_id: str) -> dict:
    with db.read() as conn:
        r = conn.execute("SELECT * FROM remediation_requests WHERE org_id=%s AND incident_id=%s AND id=%s", (ctx.org_id, incident["id"], request_id)).fetchone()
        if not r:
            raise _no("not_found", "Not found.", 404)
        _room(conn, ctx)
    return r


@_step
def dry_run(ctx: Ctx, incident: dict, request_id: str) -> dict:
    """A simulation: it checks the same conditions as an execution and says what would happen. It cannot change the shop, because it never gets further than reading."""
    r = _row(ctx, incident, request_id)
    if r["state"] not in ("pending", "approved"):
        raise _no("wrong_state", f"A dry run is possible before an execution. The request is: {STATE_WORDS[r['state']]}.")
    conditions, _ = _conditions(ctx, incident, r)
    item, action = json.loads(r["recommendation"]), ACTIONS.get(r["action_id"])
    passed = all(c["ok"] for c in conditions)
    todo = f"take commit {_commit(item)[:12]} back in the Git repository of {r['target']} and send the result through the pipeline (test, build, deploy)" if _commit(item) else f"{action.operation if action else ''} {r['target']}"
    would = f"AEGIS would ask the agent of the isolated test shop to {todo}, and wait at most {action.timeout_s} seconds." if action and action.operation and item["executable"] else f"AEGIS would do nothing: {item['whyNotExecutable']}"
    result = {"simulation": True, "changed": "nothing", "action": item["action"]["name"], "target": r["target"], "environment": r["environment"], "would": would, "why": item["why"], "conditions": conditions, "expected": item["expected"], "risks": item["sideEffects"],
              "verification": f"{item['action']['verification']}. Checked services: {', '.join(_services(item))}", "rollback": item["action"]["rollback"]}
    with db.connect() as conn:
        _lock(conn, ctx, incident["id"])
        _room(conn, ctx)
        conn.execute("INSERT INTO remediation_runs (id,request_id,org_id,incident_id,environment,kind,state,operator,operator_id,ended_at,result) VALUES (%s,%s,%s,%s,%s,'dry-run',%s,%s,%s,clock_timestamp(),%s)",
                     (uuid.uuid4(), r["id"], ctx.org_id, incident["id"], r["environment"], "passed" if passed else "blocked", ctx.email, ctx.user_id, Jsonb(result)))
        repo.add_audit(conn, ctx.org_id, incident["id"], "remediation_dry_run", f"Dry run (simulation, nothing was changed): {r['action_id']}, target {r['target']}, request {r['id']}: " + ("all conditions are met" if passed else "not possible now: " + "; ".join(c["detail"] for c in conditions if not c["ok"])), r["hypothesis_index"], actor=ctx.email)
        return one(conn, ctx.org_id, incident["id"], request_id)


def _may_run(conn, ctx: Ctx, incident_id: str, r: dict) -> None:
    """Checked right before an execution, inside its transaction."""
    now = conn.execute("SELECT clock_timestamp() AS at").fetchone()["at"]
    if r["state"] != "approved":
        raise _no("not_approved", f"Only an approved request can be executed, and only once. This one is: {STATE_WORDS[r['state']]}.")
    if r["approval_expires_at"] <= now:
        raise _no("approval_ended", f"The approval ended at {r['approval_expires_at']:%H:%M} UTC. Request it again.")
    role = conn.execute("SELECT role FROM memberships WHERE org_id=%s AND user_id=%s", (ctx.org_id, r["decided_by_id"])).fetchone()
    if not role or role["role"] not in PERMISSIONS["remediation:approve"]:
        raise _no("approval_ended", "The person who approved this may not approve actions any more. Request it again.")
    _fresh(conn, ctx, incident_id, r)
    dry = conn.execute("SELECT state, started_at FROM remediation_runs WHERE request_id=%s AND org_id=%s AND kind='dry-run' ORDER BY started_at DESC, id LIMIT 1", (r["id"], ctx.org_id)).fetchone()
    if not dry or dry["state"] != "passed" or dry["started_at"] < r["decided_at"] or dry["started_at"] < now - DRY_RUN:
        raise _no("dry_run_first", f"Do a dry run first. It must have passed after the approval, within the last {int(DRY_RUN.total_seconds() // 60)} minutes.")


@_step
def execute(ctx: Ctx, incident: dict, request_id: str, revision, confirm) -> dict:
    """Checks everything again, marks the run as started, and only then calls the agent. The answer, or its absence, is always recorded."""
    ctx.check("remediation:execute")
    r = _row(ctx, incident, request_id)
    if confirm != r["target"]:
        raise _no("confirm", f"Type the name of the target to confirm: {r['target']}.", 400)
    with db.connect() as conn:  # cheap reasons to refuse come before the telemetry is read
        _may_run(conn, ctx, incident["id"], _change(conn, ctx, incident["id"], request_id, revision))
    conditions, shop = _conditions(ctx, incident, r)
    if wrong := [c["detail"] for c in conditions if not c["ok"]]:
        raise _no("conditions", "Not executed, because a condition is not met: " + "; ".join(wrong))
    action, item, run_id = ACTIONS[r["action_id"]], json.loads(r["recommendation"]), str(uuid.uuid4())
    try:
        with db.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f"{ctx.org_id}|remediation|{r['environment']}",))
            r = _change(conn, ctx, incident["id"], request_id, revision)
            _may_run(conn, ctx, incident["id"], r)
            if busy := _busy(conn, ctx.org_id, r["environment"]):  # again under the lock of the environment: somebody else may have been faster
                raise _no("already_running", busy)
            _room(conn, ctx)
            conn.execute("UPDATE remediation_requests SET state='executing', revision=revision+1 WHERE id=%s AND org_id=%s", (r["id"], ctx.org_id))
            conn.execute("""INSERT INTO remediation_runs (id,request_id,org_id,incident_id,environment,kind,state,operator,operator_id,started_at,deadline_at,result) VALUES (%s,%s,%s,%s,%s,'execution','running',%s,%s,clock_timestamp(),clock_timestamp() + %s,%s)""",
                         (run_id, r["id"], ctx.org_id, incident["id"], r["environment"], ctx.email, ctx.user_id, timedelta(seconds=action.timeout_s), Jsonb({"simulation": False, "conditions": conditions})))
            repo.add_audit(conn, ctx.org_id, incident["id"], "remediation_started", f"Execution started: {r['action_id']}, target {r['target']}, environment {r['environment']}, request {r['id']}, run {run_id}, approved by {r['decided_by']}", r["hypothesis_index"], actor=ctx.email)
    except psycopg.errors.UniqueViolation:
        raise _no("already_running", "Another execution is running in this environment, or this request was already executed.") from None
    answer, error, attempted = {}, None, True
    try:
        answer, state = shop.run(action.operation, r["target"], run_id, action.timeout_s, _commit(item)), "succeeded"
    except executor.Failed as e:
        state, error, attempted = "failed", str(e), e.attempted
    except executor.Unknown as e:
        state, error = "timed-out" if e.timeout else "unknown", str(e)
    except Exception as e:  # whatever happens, the run gets an end
        log.error("an execution ended with an unexpected error: %s", type(e).__name__)
        state, error = "unknown", "An unexpected error. The change may have happened."
    with db.connect() as conn:
        _lock(conn, ctx, incident["id"])
        _finish(conn, run_id, state, error, {"answer": answer, "attempted": attempted}, ctx.email)
        return one(conn, ctx.org_id, incident["id"], request_id)


def _finish(conn, run_id: str, state: str, error: str | None, more: dict, actor: str, at: datetime | None = None) -> None:
    r = conn.execute("UPDATE remediation_runs SET state=%s, error=%s, ended_at=coalesce(%s, clock_timestamp()), result=result || %s WHERE id=%s AND state='running' RETURNING *", (state, error, at, Jsonb(more), run_id)).fetchone()
    if not r:  # somebody recorded its end already
        return
    conn.execute("UPDATE remediation_requests SET state=%s, revision=revision+1 WHERE id=%s AND org_id=%s", ("completed" if state == "succeeded" else "failed", r["request_id"], r["org_id"]))
    a = more.get("answer") or {}
    done = f"commit {a['takenBack'][:12]} was taken back with the new commit {a['commit'][:12]}, and version {a.get('version') or 'without a number'} went live" if a.get("takenBack") and a.get("commit") else "the service was started again"
    text = {"succeeded": f"{done}. This is not a recovery: the telemetry decides that", "failed": f"failed: {error}", "timed-out": f"no answer in time: {error}", "unknown": f"result not known: {error}"}[state]
    repo.add_audit(conn, str(r["org_id"]), r["incident_id"], "remediation_finished", f"Execution {run_id} ended: {text}", actor=actor)


def settle(org_id: str | None = None) -> bool:
    """A server that stopped in the middle of an execution cannot record its end. After the deadline the result counts as unknown, never as a success.

    Its end is the deadline, not the moment when somebody noticed: otherwise the environment stays blocked longer, and recovery is measured at the wrong time.
    Without `org_id` for all companies; each entry goes to the company of its execution. Any number of servers can do this at once.
    True: an execution still runs, or its deadline has not passed yet."""
    mine, args = (" AND org_id=%s", (org_id,)) if org_id else ("", ())
    with db.read() as conn:
        running = conn.execute("SELECT id, deadline_at < now() - %s AS late FROM remediation_runs WHERE state='running'" + mine, (GRACE, *args)).fetchall()
    for r in running:
        if r["late"]:
            with db.connect() as conn:  # one by one, so that a problem with one does not keep the others blocked
                if x := conn.execute("SELECT id, deadline_at FROM remediation_runs WHERE id=%s AND state='running' FOR UPDATE SKIP LOCKED", (r["id"],)).fetchone():
                    _finish(conn, str(x["id"]), "unknown", f"AEGIS stopped before the end was recorded. The change may have happened. Its deadline, {x['deadline_at']:%H:%M:%S} UTC, counts as the end.", {"attempted": True, "endIsDeadline": True}, "AEGIS", x["deadline_at"])
    return any(not r["late"] for r in running)


# ---------- recovery ----------

@_step
def recovery_check(ctx: Ctx, incident: dict, request_id: str) -> dict:
    """Reads the telemetry before and after the execution, and saves the judgement with its evidence."""
    with db.read() as conn:
        q = one(conn, ctx.org_id, incident["id"], request_id)
        shot = snapshots.load(conn, ctx.org_id, incident["id"], q["investigationId"])
        now = conn.execute("SELECT now() AS at").fetchone()["at"]
    run = q["execution"]
    if not run or not _touched(run):
        raise _no("nothing_to_check", "Recovery can be checked after an execution. " + ("It is still running." if run and run["state"] == "running" else "Nothing was executed."))
    if len(q["verifications"]) >= CHECKS:
        raise _no("too_many", f"This execution was already checked {CHECKS} times.")
    if not shot or not shot["checksumOk"]:
        raise _no("no_evidence", "The saved evidence of the investigation is damaged, so there are no usual values to compare with.")
    started, ended = datetime.fromisoformat(run["startedAt"]), datetime.fromisoformat(run["endedAt"])
    w = {"usual": verify.usual_window(shot["content"]), "before": verify.before_window(incident["scope"]["startedAt"], started), "after": verify.after_window(ended, ACTIONS[q["action"]].window_s)}
    if now < w["after"].end + verify.ARRIVAL:
        at = w["after"].end + verify.ARRIVAL
        raise _no("too_early", f"The telemetry after the action is watched until {w['after'].end:%H:%M:%S} UTC. Check again at {at:%H:%M:%S} UTC.", 425, retryAfter=int((at - now).total_seconds()) + 1, checkFrom=at.isoformat())
    usual, before, after = (verify.read(ctx.org_id, q["environment"], incident["scope"]["source"], x) for x in w.values())
    result = verify.compare(shot["content"], _services(q["recommendation"]), usual, before, after, w)
    with db.connect() as conn:
        kept = []
        for name, e in (("before", before), ("after", after)):
            ids = list(dict.fromkeys(i for s in result["signals"] for i in s["records"][name]))[:EVIDENCE]
            found, _ = retrieval.originals(conn, e.scope, ids, [])
            kept += [{"record": i, "window": name, "kind": o["kind"], "service": o["service"], "at": _iso(o["ts"]), "text": (o["body"] or (o["name"] if o["value"] is None else f"{o['name']} = {o['value']:g}"))[:300], "status": o["status"], "severity": o["severity"], "traceId": o["trace_id"], "sha256": o["sha"]} for i, o in sorted(found.items())]
        content = snapshots.canonical(result | {"executionId": run["id"], "investigationId": q["investigationId"], "evidence": kept})
        _lock(conn, ctx, incident["id"])
        vid = uuid.uuid4()
        sha = conn.execute("INSERT INTO remediation_verifications (id,run_id,request_id,org_id,incident_id,verdict,content,sha256,checked_by) VALUES (%s,%s,%s,%s,%s,%s,%s,encode(sha256(convert_to(%s,'UTF8')),'hex'),%s) RETURNING sha256",
                           (vid, run["id"], q["id"], ctx.org_id, incident["id"], result["verdict"], content, content, ctx.email)).fetchone()["sha256"]
        repo.add_audit(conn, ctx.org_id, incident["id"], "remediation_verified", f"Recovery checked with telemetry: {result['verdict']}. {result['reason']} Run {run['id']}, check {vid}, SHA-256 {sha}", actor=ctx.email)
        return one(conn, ctx.org_id, incident["id"], request_id)
