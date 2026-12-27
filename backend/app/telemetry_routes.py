"""Telemetry endpoints. /api/otlp/... is for machines with a connection key; /api/telemetry/... is for signed-in people."""
from __future__ import annotations

import logging
import re
import secrets
import uuid
import zlib
from datetime import datetime, timedelta, timezone

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from psycopg_pool import PoolTimeout
from starlette.concurrency import run_in_threadpool

from . import db, guard, otlp, repo
from . import telemetry_store as store
from .org_routes import _bad, _body, _name, _tx, _uuid
from .tenancy import AccessError, Ctx, require

router = APIRouter(prefix="/api")
log = logging.getLogger("aegis.telemetry")

OTLP_PREFIX = "/api/otlp/"
KEY = re.compile(r"aegis_it_[A-Za-z0-9_-]{43}")
CLASSES = {"live": "Live infrastructure", "synthetic": "Synthetic demonstration", "historical": "Historical test data"}
MAX_PACKED, MAX_UNPACKED, MAX_RECORDS, MAX_CONNECTIONS = 2_000_000, 8_000_000, 10_000, 20
PER_CONNECTION, FOR_ALL = 240, 1200  # requests per minute


# ---------- machines ----------

def _refuse(status: int, message: str, as_json: bool = True, **headers) -> Response:
    # OTLP asks for a Status message; its JSON form is readable for people as well. A protobuf client only needs the code and the headers.
    return JSONResponse({"code": status, "message": message}, status_code=status, headers={k.replace("_", "-"): v for k, v in headers.items()})


async def _read(request: Request) -> bytes | None:
    """The unpacked body, or None when it is larger than allowed. Never holds more than the limit in memory."""
    body = bytearray()
    async for part in request.stream():
        body += part
        if len(body) > MAX_PACKED:
            return None
    if request.headers.get("content-encoding", "").lower() != "gzip":
        return bytes(body)
    d = zlib.decompressobj(31)
    try:
        out = d.decompress(bytes(body), MAX_UNPACKED + 1)
    except zlib.error as e:
        raise otlp.Malformed("The body is not valid gzip.") from e
    if len(out) > MAX_UNPACKED:
        return None
    if not d.eof:
        raise otlp.Malformed("The gzip body is incomplete.")
    return out


@router.post("/otlp/v1/{signal}")
async def receive(signal: str, request: Request):
    """OTLP over HTTP. The key decides the company and the environment; nothing in the data can change that."""
    if signal not in otlp.SIGNALS:
        return _refuse(404, "Use /v1/logs, /v1/metrics or /v1/traces.")
    kind = otlp.SIGNALS[signal][0]
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    key = key.strip()
    if scheme.lower() != "bearer" or not KEY.fullmatch(key):
        return _refuse(401, "A valid AEGIS connection key is required.", WWW_Authenticate="Bearer")
    if wait := guard.limiter.check("otlp:all", FOR_ALL):
        return _refuse(429, "Too many requests.", Retry_After=str(wait))

    def find():
        with db.read() as conn:
            return store.connection_for(conn, key)

    try:
        c = await run_in_threadpool(find)
    except (psycopg.OperationalError, PoolTimeout):
        log.exception("telemetry: the database did not answer")
        return _refuse(503, "Storage is not available. Send again later.", Retry_After="30")
    if not c or c["revoked_at"]:
        if c:
            store.note_failure(c, kind, "key_revoked")
        return _refuse(401, "A valid AEGIS connection key is required.", WWW_Authenticate="Bearer")

    def refuse(status: int, reason: str, message: str, **headers):
        store.note_failure(c, kind, reason)
        return _refuse(status, message, **headers)

    if wait := guard.limiter.check(f"otlp:{c['id']}", PER_CONNECTION):
        return refuse(429, "too_many_requests", "Too many requests for this connection.", Retry_After=str(wait))
    if (org := request.headers.get("x-aegis-org")) and org != c["org_id"]:
        return refuse(403, "organization_mismatch", "This key belongs to another company.")
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime not in ("application/x-protobuf", "application/json"):
        return refuse(415, "content_type_not_supported", "Use application/x-protobuf or application/json.")
    if request.headers.get("content-encoding", "").lower() not in ("", "identity", "gzip"):
        return refuse(415, "content_encoding_not_supported", "Use gzip or no compression.")
    as_json = mime == "application/json"
    try:
        body = await _read(request)
        if body is None:
            return refuse(413, "request_too_large", "The request is too large. Send smaller batches.")

        def work():
            now = datetime.now(timezone.utc)
            data = otlp.decode(signal, body, as_json)
            n = sum(1 for _ in otlp.records(signal, data))
            if n > MAX_RECORDS:
                return None
            rows, refused = otlp.normalize_all(signal, data, c, now)
            with db.connect() as conn:
                locked = store.connection_for(conn, key, lock=True)  # a key withdrawn a moment ago must not write any more
                if not locked or locked["revoked_at"]:
                    return "revoked"
                if store.is_full(conn, c["org_id"]):
                    store.write_failures(conn, c["org_id"], c["id"], kind, [("storage_full", "")] * n)
                    return "full"
                return store.save(conn, c, kind, rows, refused)

        result = await run_in_threadpool(work)
    except otlp.Malformed as e:
        return refuse(400, "request_malformed", str(e))
    except (psycopg.OperationalError, PoolTimeout):
        log.exception("telemetry: could not store a request of connection %s", c["id"])
        return refuse(503, "storage_not_available", "Storage is not available. Send again later.", Retry_After="30")
    except psycopg.Error as e:  # the request itself cannot be stored, so sending it again would not help
        log.error("telemetry: the database refused a request of connection %s: %s", c["id"], type(e).__name__)
        return refuse(400, "storage_refused", "The records could not be stored.")
    if result is None:
        return refuse(413, "too_many_records", f"At most {MAX_RECORDS} records per request. Send smaller batches.")
    if result == "revoked":
        return refuse(401, "key_revoked", "A valid AEGIS connection key is required.")
    if result == "full":
        return _refuse(507, "The telemetry storage of this company is full.")
    if store.purge_due():
        await run_in_threadpool(_purge)
    message = "refused: " + ", ".join(result["reasons"]) if result["refused"] else ""
    return Response(otlp.response(signal, result["refused"], message, as_json), media_type=mime)


def _purge() -> None:
    try:
        with db.connect() as conn:
            store.purge(conn)
    except (psycopg.Error, PoolTimeout):
        log.exception("telemetry: old records could not be deleted")


# ---------- people: connections ----------

@router.get("/telemetry/overview")
def overview(ctx: Ctx = Depends(require("read"))):
    with db.connect() as conn:
        return store.overview(conn, ctx.org_id) | {"canManage": ctx.can("telemetry:manage"), "classes": CLASSES}


@router.post("/telemetry/connections")
async def create_connection(request: Request, ctx: Ctx = Depends(require("telemetry:manage"))):
    b = await _body(request)
    name, env, cls = _name(b.get("name"), "The connection name"), str(b.get("environment") or "").strip().lower(), b.get("source")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", env):
        raise _bad("The environment must have 1 to 40 letters, digits, dots or dashes, for example staging.")
    if not isinstance(cls, str) or cls not in CLASSES:
        raise _bad("Choose what kind of data this is: live, synthetic or historical.")
    cid, key = str(uuid.uuid4()), "aegis_it_" + secrets.token_urlsafe(32)

    def work(conn):
        conn.execute("SELECT 1 FROM organizations WHERE id=%s FOR UPDATE", (ctx.org_id,))
        if conn.execute("SELECT count(*) AS n FROM telemetry_connections WHERE org_id=%s AND revoked_at IS NULL", (ctx.org_id,)).fetchone()["n"] >= MAX_CONNECTIONS:
            raise _bad(f"A company can have at most {MAX_CONNECTIONS} active connections.", 409)
        conn.execute("INSERT INTO telemetry_connections (id,org_id,name,environment,data_class,token_hash,token_hint,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                     (cid, ctx.org_id, name, env, cls, store.digest(key), key[-4:], ctx.email or repo.ACTOR))
        repo.add_audit(conn, ctx.org_id, None, "telemetry_connection_created", f"Telemetry connection created: {name} ({env}, {CLASSES[cls]}), key ending in {key[-4:]}", actor=ctx.email)

    await _tx(work)
    return JSONResponse({"id": cid, "name": name, "environment": env, "source": cls, "key": key}, status_code=201)


@router.delete("/telemetry/connections/{connection_id}")
async def revoke_connection(connection_id: str, ctx: Ctx = Depends(require("telemetry:manage"))):
    """Withdraws the key. What was received stays until its retention time ends."""
    cid = _uuid(connection_id)

    def work(conn):
        r = conn.execute("UPDATE telemetry_connections SET revoked_at=now() WHERE id=%s AND org_id=%s AND revoked_at IS NULL RETURNING name,environment,token_hint", (cid, ctx.org_id)).fetchone()
        if not r:
            raise _bad("Not found.", 404)
        repo.add_audit(conn, ctx.org_id, None, "telemetry_connection_revoked", f"Telemetry connection revoked: {r['name']} ({r['environment']}), key ending in {r['token_hint']}", actor=ctx.email)

    await _tx(work)
    return {"revoked": cid}


# ---------- people: explorer ----------

def _time(v: str) -> datetime:
    try:
        t = datetime.fromisoformat(v)
    except ValueError:
        raise _bad("Times must look like 2026-01-31T10:00:00Z.") from None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def filters(minutes: int = 60, start: str = "", end: str = "", service: str = "", environment: str = "", source: str = "", q: str = "") -> dict:
    """The shared filters. Without start and end: the last `minutes`."""
    stop = _time(end) if end else datetime.now(timezone.utc) + otlp.FUTURE
    begin = _time(start) if start else (_time(end) if end else datetime.now(timezone.utc)) - timedelta(minutes=min(max(minutes, 1), 60 * 24 * 31))
    if begin >= stop:
        raise _bad("The start must be before the end.")
    if "\x00" in service + environment + source + q:
        raise _bad("Invalid character in a filter.")
    return {"start": begin, "end": stop, "service": service.strip().lower()[:120] or None, "environment": environment.strip().lower()[:40] or None, "source": source or None, "q": q.strip()[:200] or None}


@router.get("/telemetry/logs")
def logs(level: str = "", trace_id: str = "", before: str = "", limit: int = 100, f: dict = Depends(filters), ctx: Ctx = Depends(require("read"))):
    levels = [x for x in level.upper().split(",") if x]
    if any(x not in otlp.LEVELS for x in levels):
        raise _bad(f"Unknown level. Use {', '.join(otlp.LEVELS)}.")
    cursor = None
    if before:
        at, _, rid = before.partition("|")
        if not re.fullmatch(r"\d{1,18}", rid):
            raise _bad("Invalid page marker.")
        cursor = (_time(at.replace(" ", "+")), int(rid))
    with db.read() as conn:
        return store.logs(conn, ctx.org_id, f | {"levels": levels, "trace_id": _trace(trace_id) if trace_id else None}, min(max(limit, 1), 200), cursor)


@router.get("/telemetry/metrics")
def metrics(name: str = "", f: dict = Depends(filters), ctx: Ctx = Depends(require("read"))):
    """Without a name: the known metrics. With a name: its series in the time range."""
    if "\x00" in name:
        raise _bad("Invalid character in a filter.")
    with db.read() as conn:
        return store.metric_series(conn, ctx.org_id, f | {"name": name[:200], "q": None}) if name else {"metrics": store.metric_names(conn, ctx.org_id, f)}


def _trace(v: str) -> str:
    if not re.fullmatch(r"[0-9a-fA-F]{32}", v):
        raise _bad("A trace id has 32 characters: 0-9 and a-f.")
    return v.lower()


@router.get("/telemetry/traces")
def traces(errors: bool = False, min_ms: float = 0, limit: int = 50, f: dict = Depends(filters), ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        return {"traces": store.traces(conn, ctx.org_id, f, errors, max(min_ms, 0), min(max(limit, 1), 100))}


@router.get("/telemetry/traces/{trace_id}")
def trace(trace_id: str, ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        t = store.trace(conn, ctx.org_id, _trace(trace_id))
    if not t:
        raise _bad("Not found.", 404)
    return t


@router.get("/telemetry/records/{record_id}")
def record(record_id: int, ctx: Ctx = Depends(require("read"))):
    with db.read() as conn:
        r = store.record(conn, ctx.org_id, record_id) if 0 < record_id < 2**63 else None
    if not r:
        raise _bad("Not found.", 404)
    return r
