"""Remediation of an incident over HTTP. The company always comes from the session, and every rule is in remediation/workflow.py."""
from __future__ import annotations

import asyncio
import logging
import unicodedata

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool

from . import db
from .intelligence.errors import RunError
from .org_routes import _bad, _body, _uuid
from .remediation import executor, report, workflow
from .run_routes import _incident, refusal
from .tenancy import AccessError, Ctx, require

router = APIRouter(prefix="/api")
BASE = "/incidents/{incident_id}/remediation"
ONE = BASE + "/{request_id}"


log = logging.getLogger("aegis.remediation")
SETTLE_S, REST_S = 15, 6 * 3600  # while something can run here; otherwise rarely, because every look wakes a sleeping database


async def settle_forever() -> None:
    """Runs next to the API from its start. An execution whose server died gets its end here, without anybody opening a page."""
    while True:
        try:
            wait = SETTLE_S if await run_in_threadpool(workflow.settle) or executor.configured() else REST_S
        except Exception as e:  # noqa: BLE001  the database may be away; this must go on
            log.error("lost executions could not be looked for: %s", type(e).__name__)
            wait = 4 * SETTLE_S
        await asyncio.sleep(wait)


def _attempt(step: str, permission: str):
    """Like require(...), for the steps that change something: an attempt without the right is in the audit log too."""
    check = require("read")

    async def dependency(request: Request) -> Ctx:
        ctx = await check(request)
        try:
            ctx.check(permission)
        except AccessError as e:
            await run_in_threadpool(workflow.refused, ctx, step, request.path_params["incident_id"], e, _known_id(request.path_params.get("request_id")))
            raise
        return ctx

    dependency.permission = permission
    return dependency


def _known_id(value) -> str | None:
    try:
        return _uuid(value)
    except AccessError:
        return None


async def _flat(request: Request) -> dict:
    """The body of a step: a flat list of short values. Everything else is refused here, with a message that repeats nothing of it."""
    try:
        b = await _body(request)
    except RecursionError:
        raise _bad("The data is nested too deeply.") from None
    if any(isinstance(v, (dict, list)) for v in b.values()):
        raise _bad("The data must not be nested.")
    if any(unicodedata.category(c) in ("Cc", "Cs") and c not in "\t\n\r" for v in b.values() if isinstance(v, str) for c in v):
        raise _bad("The text has characters that cannot be stored. Please type it again.")
    return b


async def _do(ctx: Ctx, incident_id: str, step, *a):
    def work():
        with db.read() as conn:
            incident = _incident(conn, ctx, incident_id)
        if not incident["scope"]:
            raise RunError(409, "no_telemetry", "This incident has pasted text, not stored telemetry. Remediation needs stored telemetry, because recovery is checked with it.")
        return step(ctx, incident, *a)

    return await run_in_threadpool(work)


async def _change(name: str, ctx: Ctx, incident_id: str, request_id: str | None, request: Request | None, step):
    """One step that changes something. `step` gets the body and the checked id. Whatever refuses it, the attempt is in the audit log."""
    b = {}
    try:
        b = await _flat(request) if request else {}
        return await _do(ctx, incident_id, *step(b, _uuid(request_id) if request_id is not None else None))
    except (RunError, AccessError) as e:
        decision = b.get("decision")
        await run_in_threadpool(workflow.refused, ctx, name, incident_id, e, _known_id(request_id), decision if isinstance(decision, str) else None)
        if isinstance(e, RunError):
            return refusal(e)
        raise


@router.get(BASE)
async def overview(incident_id: str, ctx: Ctx = Depends(require("read"))):
    """Recommendations of the newest investigation, and all requests with their dry runs, execution and recovery checks."""
    try:
        return await _do(ctx, incident_id, workflow.overview)
    except RunError as e:
        return refusal(e)


@router.post(BASE)
async def request_action(incident_id: str, request: Request, ctx: Ctx = Depends(_attempt("request", "investigate"))):
    return await _change("request", ctx, incident_id, None, request, lambda b, _: (workflow.request, b))


@router.post(ONE + "/decision")
async def decide(incident_id: str, request_id: str, request: Request, ctx: Ctx = Depends(_attempt("decide", "investigate"))):
    """approve and reject need the right to approve; the person who requested may cancel."""
    return await _change("decide", ctx, incident_id, request_id, request, lambda b, i: (workflow.decide, i, b.get("decision"), b.get("reason"), b.get("revision")))


@router.post(ONE + "/dry-run")
async def dry_run(incident_id: str, request_id: str, ctx: Ctx = Depends(_attempt("dry run", "investigate"))):
    return await _change("dry run", ctx, incident_id, request_id, None, lambda _, i: (workflow.dry_run, i))


@router.post(ONE + "/execute")
async def execute(incident_id: str, request_id: str, request: Request, ctx: Ctx = Depends(_attempt("execute", "investigate"))):
    """Needs the right to execute, which is checked in the workflow."""
    return await _change("execute", ctx, incident_id, request_id, request, lambda b, i: (workflow.execute, i, b.get("revision"), b.get("confirm")))


@router.post(ONE + "/recovery")
async def recovery(incident_id: str, request_id: str, ctx: Ctx = Depends(_attempt("recovery check", "investigate"))):
    return await _change("recovery check", ctx, incident_id, request_id, None, lambda _, i: (workflow.recovery_check, i))


@router.get(ONE + "/report")
async def final_report(incident_id: str, request_id: str, format: str = "json", ctx: Ctx = Depends(require("read"))):
    if format not in ("json", "md"):
        raise _bad("The format is json or md.")
    request_id = _uuid(request_id)

    def make(ctx: Ctx, incident: dict):
        with db.read() as conn:
            return report.build(conn, ctx.org_id, ctx.org_name, incident, request_id)

    try:
        r = await _do(ctx, incident_id, make)
    except RunError as e:
        return refusal(e)
    if format == "md" and isinstance(r, dict):
        return PlainTextResponse(report.markdown(r), media_type="text/markdown; charset=utf-8", headers={"content-disposition": f'attachment; filename="aegis-remediation-{request_id}.md"'})
    return r


@router.get("/orgs/remediation-history")
async def history(ctx: Ctx = Depends(require("read"))):
    """Every dry run and execution of the company, newest first."""
    return await run_in_threadpool(workflow.history, ctx)
