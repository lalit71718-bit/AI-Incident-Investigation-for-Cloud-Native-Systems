"""Investigations of stored telemetry over HTTP: starting one, and reading saved runs. The company always comes from the session."""
from __future__ import annotations

import asyncio
import json
import threading

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from . import body, db, guard, opinion, repo
from .core import redact_items
from .intelligence import related, retrieval, snapshots
from .intelligence.errors import RunError
from .intelligence.run import Run
from .org_routes import _bad, _uuid
from .tenancy import Ctx, require

router = APIRouter(prefix="/api")


def refusal(e: RunError) -> JSONResponse:
    headers = {"Retry-After": str(e.extra["retryAfter"])} if "retryAfter" in e.extra else None
    return JSONResponse({"error": e.message, "code": e.code, **e.extra}, status_code=e.status, headers=headers)


async def start(request: Request, ctx: Ctx, incident: dict, stream: bool):
    """A refusal keeps its own status in both forms. When the page is closed, the run is stopped and gives back what it holds."""
    run, loop, q = Run(ctx, incident), asyncio.get_running_loop(), asyncio.Queue()
    put = lambda m: loop.call_soon_threadsafe(q.put_nowait, m)

    def work():
        try:
            put(("result", run.work(lambda: put(("admitted", None)), lambda s: put(("step", s)))))
        except RunError as e:
            put(("error", e))
        except retrieval.Stopped:
            put(("stopped", None))

    def leave():
        threading.Thread(target=run.stop, daemon=True).start()  # cancelling a query waits for the database

    async def closed():
        """The body was read, so the next message of the connection is its end. request.is_disconnected() never sees it behind a middleware."""
        try:
            while (await request.receive())["type"] != "http.disconnect":
                pass
            q.put_nowait(("closed", None))
        except RuntimeError:
            pass

    async def messages():
        done = False
        watch = None if stream else asyncio.create_task(closed())  # a stream is cancelled by the framework itself
        try:
            while not done:
                m = await q.get()
                if m[0] == "closed":
                    return
                done = m[0] in ("result", "error", "stopped")
                yield m
        finally:
            if watch:
                watch.cancel()
            if not done:
                leave()

    threading.Thread(target=work, daemon=True).start()
    source = messages()
    if stream:
        kind, value = await anext(source, ("stopped", None))
        if kind == "error":
            return refusal(value)

        async def lines():
            try:
                async for k, v in source:
                    if k == "step":
                        yield json.dumps({"type": "step", **v}) + "\n"
                    elif k == "result":
                        yield json.dumps({"type": "result", "result": v}) + "\n"
                    elif k == "error":
                        yield json.dumps({"type": "error", "error": v.message, "code": v.code}) + "\n"
            finally:
                await source.aclose()

        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})
    try:
        async for kind, value in source:
            if kind == "result":
                return value
            if kind == "error":
                return refusal(value)
    finally:
        await source.aclose()
    return JSONResponse({"error": "The page was closed."}, status_code=499)


def _incident(conn, ctx: Ctx, incident_id: str) -> dict:
    inc = repo.get_incident(conn, ctx.org_id, incident_id) if "\x00" not in incident_id else None
    if not inc:
        raise _bad("Not found.", 404)
    return inc


@router.get("/incidents/{incident_id}/runs")
async def runs(incident_id: str, ctx: Ctx = Depends(require("read"))):
    def work():
        with db.read() as conn:
            _incident(conn, ctx, incident_id)
            return {"runs": repo.runs_of(conn, ctx.org_id, incident_id)}

    return await run_in_threadpool(work)


@router.get("/incidents/{incident_id}/runs/{run_id}")
async def one_run(incident_id: str, run_id: str, ctx: Ctx = Depends(require("read"))):
    """With the evidence exactly as it was saved, and how much telemetry arrived for the same windows since."""
    run_id = _uuid(run_id)

    def work():
        with db.read() as conn:
            inc = _incident(conn, ctx, incident_id)
            r = repo.run_of(conn, ctx.org_id, incident_id, run_id)
            if not r:
                raise _bad("Not found.", 404)
            shot = snapshots.load(conn, ctx.org_id, incident_id, run_id)
            late = retrieval.late(conn, ctx.org_id, shot["content"]["scope"]) if shot and shot["content"] else None
            said = opinion.of_run(conn, ctx.org_id, run_id)
        # A reported incident has no snapshot; its own lines are the evidence. Samples are not shown again by themselves.
        lines = redact_items(inc["telemetry"]) if not shot and not inc["scope"] and inc["source"] == "submitted" else None
        return {"run": r, "snapshot": shot, "lateRecords": late, "telemetry": lines, "opinions": said, "gemini": opinion.status()}

    return await run_in_threadpool(work)


@router.post("/incidents/{incident_id}/runs/{run_id}/opinion")
async def second_opinion(incident_id: str, run_id: str, request: Request, ctx: Ctx = Depends(require("investigate"))):
    """Asks Gemini about the saved evidence of one run. The answer is saved beside the run and changes nothing of it. A failed request is saved too, and is no error here."""
    run_id = _uuid(run_id)
    if wait := guard.check_rate(request, "investigate", *guard.investigate_limits()):
        return refusal(RunError(429, "too_many", "Too many requests. Please wait a moment.", retryAfter=wait))

    def work():
        with db.read() as conn:
            _incident(conn, ctx, incident_id)
            if not repo.run_of(conn, ctx.org_id, incident_id, run_id):
                raise _bad("Not found.", 404)
        return {"opinion": opinion.ask(ctx, incident_id, run_id)}

    try:
        return await run_in_threadpool(work)
    except RunError as e:
        return refusal(e)


@router.get("/incidents/{incident_id}/related")
async def related_incidents(incident_id: str, ctx: Ctx = Depends(require("read"))):
    """Suggestions of AEGIS and what people decided about them."""
    def work():
        with db.read() as conn:
            _incident(conn, ctx, incident_id)
            return related.listed(conn, ctx.org_id, incident_id)

    return await run_in_threadpool(work)


@router.get("/incidents/{incident_id}/related/{other}")
async def compare_incidents(incident_id: str, other: str, ctx: Ctx = Depends(require("read"))):
    """Compares any two incidents of the company, also unrelated ones. Saves nothing."""
    if incident_id == other:
        raise _bad("Choose two different incidents.")

    def work():
        with db.read() as conn:
            _incident(conn, ctx, incident_id)
            _incident(conn, ctx, other)
            return related.look(conn, ctx.org_id, incident_id, other)

    return await run_in_threadpool(work)


@router.post("/incidents/{incident_id}/related/{other}")
async def decide_related(incident_id: str, other: str, request: Request, ctx: Ctx = Depends(require("diagnosis:review"))):
    """Accept, reject or reopen. `revision` is the one the person saw, so that nobody decides about something that has changed."""
    b = await body.parse(request)
    if not isinstance(b, dict) or b.get("action") not in list(related.MOVES):
        raise _bad("action must be accept, reject or reopen")
    if type(b.get("revision")) is not int:
        raise _bad("revision is required")
    if not isinstance(b.get("note", ""), str) or "\x00" in b.get("note", ""):
        raise _bad("note must be text")
    note = " ".join(b.get("note", "").split())[:300]

    def work():
        with db.connect() as conn:
            _incident(conn, ctx, incident_id)
            _incident(conn, ctx, other)
            return related.decide(conn, ctx.org_id, incident_id, other, b["action"], b["revision"], ctx.email, note)

    try:
        return await run_in_threadpool(work)
    except RunError as e:
        return refusal(e)


@router.get("/telemetry/snapshots")
async def storage(ctx: Ctx = Depends(require("read"))):
    def work():
        with db.read() as conn:
            return snapshots.usage(conn, ctx.org_id)

    return await run_in_threadpool(work)
