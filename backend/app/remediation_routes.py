"""Remediation of an incident over HTTP. The company always comes from the session, and every rule is in remediation/workflow.py."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool

from . import db
from .intelligence.errors import RunError
from .org_routes import _bad, _body, _uuid
from .remediation import report, workflow
from .run_routes import _incident, refusal
from .tenancy import Ctx, require

router = APIRouter(prefix="/api")
BASE = "/incidents/{incident_id}/remediation"
ONE = BASE + "/{request_id}"


async def _do(ctx: Ctx, incident_id: str, step, *a):
    def work():
        with db.read() as conn:
            incident = _incident(conn, ctx, incident_id)
        if not incident["scope"]:
            raise RunError(409, "no_telemetry", "This incident has pasted text, not stored telemetry. Remediation needs stored telemetry, because recovery is checked with it.")
        return step(ctx, incident, *a)

    try:
        return await run_in_threadpool(work)
    except RunError as e:
        return refusal(e)


@router.get(BASE)
async def overview(incident_id: str, ctx: Ctx = Depends(require("read"))):
    """Recommendations of the newest investigation, and all requests with their dry runs, execution and recovery checks."""
    return await _do(ctx, incident_id, workflow.overview)


@router.post(BASE)
async def request_action(incident_id: str, request: Request, ctx: Ctx = Depends(require("investigate"))):
    return await _do(ctx, incident_id, workflow.request, await _body(request))


@router.post(ONE + "/decision")
async def decide(incident_id: str, request_id: str, request: Request, ctx: Ctx = Depends(require("investigate"))):
    """approve and reject need the right to approve; the person who requested may cancel."""
    b = await _body(request)
    return await _do(ctx, incident_id, workflow.decide, _uuid(request_id), b.get("decision"), b.get("reason"), b.get("revision"))


@router.post(ONE + "/dry-run")
async def dry_run(incident_id: str, request_id: str, ctx: Ctx = Depends(require("investigate"))):
    return await _do(ctx, incident_id, workflow.dry_run, _uuid(request_id))


@router.post(ONE + "/execute")
async def execute(incident_id: str, request_id: str, request: Request, ctx: Ctx = Depends(require("investigate"))):
    """Needs the right to execute. It is checked in the workflow, so that a refused attempt is in the audit log."""
    b = await _body(request)
    return await _do(ctx, incident_id, workflow.execute, _uuid(request_id), b.get("revision"), b.get("confirm"))


@router.post(ONE + "/recovery")
async def recovery(incident_id: str, request_id: str, ctx: Ctx = Depends(require("investigate"))):
    return await _do(ctx, incident_id, workflow.recovery_check, _uuid(request_id))


@router.get(ONE + "/report")
async def final_report(incident_id: str, request_id: str, format: str = "json", ctx: Ctx = Depends(require("read"))):
    if format not in ("json", "md"):
        raise _bad("The format is json or md.")
    request_id = _uuid(request_id)

    def make(ctx: Ctx, incident: dict):
        with db.read() as conn:
            return report.build(conn, ctx.org_id, ctx.org_name, incident, request_id)

    r = await _do(ctx, incident_id, make)
    if format == "md" and isinstance(r, dict):
        return PlainTextResponse(report.markdown(r), media_type="text/markdown; charset=utf-8", headers={"content-disposition": f'attachment; filename="aegis-remediation-{request_id}.md"'})
    return r


@router.get("/orgs/remediation-history")
async def history(ctx: Ctx = Depends(require("read"))):
    """Every dry run and execution of the company, newest first."""
    return await run_in_threadpool(workflow.history, ctx)
