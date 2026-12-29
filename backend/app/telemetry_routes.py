"""Telemetry endpoints. /api/otlp/... is for machines with a connection key; /api/telemetry/... is for signed-in people."""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
import threading
import time
import uuid
import zlib
from collections import Counter
from datetime import datetime, timedelta, timezone
from weakref import WeakKeyDictionary

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from psycopg_pool import PoolTimeout
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from . import db, detection, guard, live_map, otlp, repo
from . import telemetry_store as store
from .org_routes import _bad, _body, _name, _tx, _uuid
from .tenancy import AccessError, Ctx, require

router = APIRouter(prefix="/api")
log = logging.getLogger("aegis.telemetry")

OTLP_PREFIX = "/api/otlp/"
KEY = re.compile(r"aegis_it_[A-Za-z0-9_-]{43}")
CLASSES = {"live": "Live infrastructure", "synthetic": "Synthetic demonstration", "historical": "Historical test data"}
MAX_PACKED, MAX_UNPACKED, MAX_RECORDS, MAX_CONNECTIONS = 1_000_000, 4_000_000, 10_000, 20
PER_CONNECTION, PER_COMPANY, BAD_KEYS = 240, 480, 60  # requests per minute; BAD_KEYS per sender address
OPEN_PER_COMPANY, OPEN = 4, 24  # requests being received or waiting at the same time
READ_S, WAIT_S = 15, 20
CLEAN_FIRST_S, CLEAN_EVERY_S, CLEAN_RETRY_S = 30, 6 * 3600, 300  # rarely, because every run wakes a sleeping database


# ---------- machines ----------

def _refuse(status: int, message: str, as_json: bool = True, **headers) -> Response:
    # OTLP asks for a Status message; its JSON form is readable for people as well. A protobuf client only needs the code and the headers.
    return JSONResponse({"code": status, "message": message}, status_code=status, headers={k.replace("_", "-"): v for k, v in headers.items()})


async def _read(request: Request) -> bytes | None:
    """The body as sent, or None when it is larger than allowed."""
    size = request.headers.get("content-length", "")
    if size.isdigit() and int(size) > MAX_PACKED:
        return None
    body = bytearray()
    async for part in request.stream():
        body += part
        if len(body) > MAX_PACKED:
            return None
    return bytes(body)


def _unpack(body: bytes) -> bytes:
    d = zlib.decompressobj(31)
    try:
        out = d.decompress(body, MAX_UNPACKED + 1)
    except zlib.error as e:
        raise otlp.Malformed("The body is not valid gzip.") from e
    if len(out) > MAX_UNPACKED:
        raise otlp.TooLarge("request_too_large")
    if not d.eof or d.unused_data:
        raise otlp.Malformed("The gzip body is incomplete or has something after its end.")
    return out


class _Loop:
    """What belongs to one event loop: one request is unpacked and stored at a time, so that many large ones cannot fill the memory together."""

    def __init__(self) -> None:
        self.work, self.keys = asyncio.Semaphore(1), asyncio.Lock()


_loops: WeakKeyDictionary = WeakKeyDictionary()
_open: Counter = Counter()  # company -> requests in progress


def _here() -> _Loop:
    return _loops.setdefault(asyncio.get_running_loop(), _Loop())


class _Keys:
    """The keys in use, kept in memory. An invented key is recognised here, so it costs no database query and uses up nothing that real senders need."""
    AGAIN_S = 5  # an unknown key makes the list load again at most this often

    def __init__(self) -> None:
        self.forget()

    def forget(self) -> None:
        self.known: dict[str, dict] = {}
        self.at, self.failed, self.version = -1e9, -1e9, getattr(self, "version", 0) + 1

    async def find(self, key: str) -> dict | None:
        """The connection of this key, or None. Raises OperationalError or PoolTimeout while the list cannot be loaded."""
        h = store.digest(key)
        if (c := self.known.get(h)) or time.monotonic() - self.at < self.AGAIN_S:
            return c
        async with _here().keys:
            now = time.monotonic()
            if h in self.known or now - self.at < self.AGAIN_S:
                return self.known.get(h)
            if now - self.failed < self.AGAIN_S:
                raise psycopg.OperationalError("the keys could not be loaded a moment ago")
            version = self.version

            def load():
                with db.read() as conn:
                    return store.all_keys(conn)

            try:
                known = await run_in_threadpool(load)
            except (psycopg.OperationalError, PoolTimeout):
                self.failed = time.monotonic()
                raise
            if version == self.version:
                self.at = now  # not when a key changed meanwhile: then the next unknown key loads the list again
            self.known = known
            return known.get(h)


keys = _Keys()
strangers = guard.RateLimiter()  # its own, so that invented addresses cannot fill the one that protects signing in


@router.post("/otlp/v1/{signal}")
async def receive(signal: str, request: Request):
    """OTLP over HTTP. The key decides the company and the environment; nothing in the data can change that."""
    if signal not in otlp.SIGNALS:
        return _refuse(404, "Use /v1/logs, /v1/metrics or /v1/traces.")
    kind = otlp.SIGNALS[signal][0]
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    key = key.strip()

    def unknown():
        # Only senders without a valid key are counted by address. An address can be invented, so nothing else depends on it.
        if wait := strangers.check(f"otlp:{guard.client_key(request)[:64]}", BAD_KEYS):
            return _refuse(429, "Too many requests without a valid key.", Retry_After=str(wait))
        return _refuse(401, "A valid AEGIS connection key is required.", WWW_Authenticate="Bearer")

    if scheme.lower() != "bearer" or not KEY.fullmatch(key):
        return unknown()
    try:
        c = await keys.find(key)
    except (psycopg.OperationalError, PoolTimeout):
        log.error("telemetry: the connection keys could not be loaded")
        return _refuse(503, "Storage is not available. Send again later.", Retry_After="30")
    if not c:
        return unknown()

    def refuse(status: int, reason: str, message: str, **headers):
        store.note_failure(c, kind, reason)
        return _refuse(status, message, **headers)

    org = c["org_id"]
    if wait := guard.limiter.check(f"otlp:{c['id']}", PER_CONNECTION) or guard.limiter.check(f"otlp:org:{org}", PER_COMPANY):
        return refuse(429, "too_many_requests", "Too many requests.", Retry_After=str(wait))
    if c["revoked_at"]:
        return refuse(401, "key_revoked", "A valid AEGIS connection key is required.", WWW_Authenticate="Bearer")
    if (named := request.headers.get("x-aegis-org")) and named != org:
        return refuse(403, "organization_mismatch", "This key belongs to another company.")
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime not in ("application/x-protobuf", "application/json"):
        return refuse(415, "content_type_not_supported", "Use application/x-protobuf or application/json.")
    packing = request.headers.get("content-encoding", "").strip().lower()
    if packing not in ("", "identity", "gzip"):
        return refuse(415, "content_encoding_not_supported", "Use gzip or no compression.")
    if _open[org] >= OPEN_PER_COMPANY:
        return refuse(429, "too_many_at_once", "Too many requests at the same time.", Retry_After="1")
    if _open.total() >= OPEN:
        return refuse(503, "server_busy", "The server is busy. Send again later.", Retry_After="2")
    _open[org] += 1
    try:
        return await _take(signal, kind, key, c, request, mime, packing == "gzip", refuse)
    finally:
        _open[org] -= 1
        if not _open[org]:
            del _open[org]


async def _take(signal: str, kind: str, key: str, c: dict, request: Request, mime: str, packed: bool, refuse) -> Response:
    as_json = mime == "application/json"
    try:
        async with asyncio.timeout(READ_S):
            body = await _read(request)
    except TimeoutError:
        return refuse(408, "request_too_slow", "The request took too long to arrive.")
    if body is None:
        return refuse(413, "request_too_large", "The request is too large. Send smaller batches.")

    def work():
        now = datetime.now(timezone.utc)
        data = otlp.decode(signal, _unpack(body) if packed else body, as_json)
        n = 0
        for _ in otlp.records(signal, data):
            n += 1
            if n > MAX_RECORDS:
                raise otlp.TooLarge("too_many_records")
        done: Counter = Counter()
        reasons: set[str] = set()
        with db.connect() as conn:  # all parts of a request are stored, or none
            locked = store.lock_connection(conn, key)  # a key withdrawn a moment ago must not write any more
            if not locked or locked["revoked_at"]:
                return None
            for rows, refused in otlp.batches(signal, data, locked, now):
                part = store.save(conn, locked, kind, rows, refused)
                reasons |= set(part.pop("reasons"))
                done.update(part)
        return done, sorted(reasons)

    slot = _here().work
    try:
        async with asyncio.timeout(WAIT_S):
            await slot.acquire()
    except TimeoutError:
        return refuse(503, "server_busy", "The server is busy. Send again later.", Retry_After="5")
    try:
        result = await run_in_threadpool(work)
    except otlp.Malformed as e:
        return refuse(400, "request_malformed", str(e))
    except otlp.TooLarge as e:
        return refuse(413, str(e), TOO_LARGE[str(e)])
    except (psycopg.OperationalError, PoolTimeout):
        log.exception("telemetry: could not store a request of connection %s", c["id"])
        return refuse(503, "storage_not_available", "Storage is not available. Send again later.", Retry_After="30")
    except psycopg.Error as e:  # the request itself cannot be stored, so sending it again would not help
        log.error("telemetry: the database refused a request of connection %s: %s", c["id"], type(e).__name__)
        return refuse(400, "storage_refused", "The records could not be stored.")
    finally:
        slot.release()
    if result is None:
        keys.forget()
        return refuse(401, "key_revoked", "A valid AEGIS connection key is required.", WWW_Authenticate="Bearer")
    done, reasons = result
    detection.arrived(c, not done["full"])
    clean = BackgroundTask(_clean) if done["full"] or store.purge_due() else None  # after the answer has been sent
    if done["full"] and not done["stored"] and not done["duplicates"]:
        r = _refuse(507, "The telemetry storage is full.")
        r.background = clean
        return r
    message = "refused: " + ", ".join(reasons) if done["refused"] else ""
    return Response(otlp.response(signal, done["refused"], message, as_json), media_type=mime, background=clean)


TOO_LARGE = {
    "request_too_large": "The request is too large. Send smaller batches.",
    "too_many_records": f"At most {MAX_RECORDS} records per request. Send smaller batches.",
    "request_too_complex": f"At most {otlp.MAX_PARTS} objects and lists per request. Send smaller batches.",
    "request_expands_too_much": "The records are too large together, each counted with its resource. Send smaller batches.",
}


# ---------- cleaning ----------
_cleaning = threading.Lock()
_clean_state: dict = {"lastAt": None, "failed": False}


def _clean() -> bool:
    """Deletes everything that is past its retention time, in small steps. False when it did not finish; what was deleted until then stays deleted."""
    if not _cleaning.acquire(blocking=False):
        return True  # already running
    try:
        for _ in range(1000):
            with db.connect() as conn:
                n = store.purge(conn)
            if n < store.PURGE_ROWS:
                break
        _clean_state.update(lastAt=datetime.now(timezone.utc).isoformat(), failed=False)
        return True
    except Exception:  # whatever happens here must not stop the next try or the intake
        log.exception("telemetry: old records could not be deleted; the next try follows")
        _clean_state["failed"] = True
        return False
    finally:
        _cleaning.release()


async def clean_forever() -> None:
    """Runs next to the API, whether or not anything arrives."""
    await asyncio.sleep(CLEAN_FIRST_S)
    while True:
        await asyncio.sleep(CLEAN_EVERY_S if await run_in_threadpool(_clean) else CLEAN_RETRY_S)


# ---------- people: connections ----------

@router.get("/telemetry/overview")
def overview(ctx: Ctx = Depends(require("read"))):
    with db.connect() as conn:
        return store.overview(conn, ctx.org_id) | {"cleaning": dict(_clean_state), "canManage": ctx.can("telemetry:manage"), "classes": CLASSES}


def _new_key() -> str:
    return "aegis_it_" + secrets.token_urlsafe(32)


def _slow_down(ctx: Ctx) -> None:
    if guard.limiter.check(f"telemetry:keys:{ctx.org_id}", 60, 3600):
        raise _bad("Too many new keys. Try again in an hour.", 429)


@router.post("/telemetry/connections")
async def create_connection(request: Request, ctx: Ctx = Depends(require("telemetry:manage"))):
    b = await _body(request)
    name, env, cls = _name(b.get("name"), "The connection name"), str(b.get("environment") or "").strip().lower(), b.get("source")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", env):
        raise _bad("The environment must have 1 to 40 letters, digits, dots or dashes, for example staging.")
    if not isinstance(cls, str) or cls not in CLASSES:
        raise _bad("Choose what kind of data this is: live, synthetic or historical.")
    _slow_down(ctx)
    cid, key = str(uuid.uuid4()), _new_key()

    def work(conn):
        conn.execute("SELECT 1 FROM organizations WHERE id=%s FOR UPDATE", (ctx.org_id,))
        if conn.execute("SELECT count(*) AS n FROM telemetry_connections WHERE org_id=%s AND revoked_at IS NULL", (ctx.org_id,)).fetchone()["n"] >= MAX_CONNECTIONS:
            raise _bad(f"A company can have at most {MAX_CONNECTIONS} active connections.", 409)
        conn.execute("INSERT INTO telemetry_connections (id,org_id,name,environment,data_class,token_hash,token_hint,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                     (cid, ctx.org_id, name, env, cls, store.digest(key), key[-4:], ctx.email or repo.ACTOR))
        repo.add_audit(conn, ctx.org_id, None, "telemetry_connection_created", f"Telemetry connection created: {name} ({env}, {CLASSES[cls]}), key ending in {key[-4:]}", actor=ctx.email)

    await _tx(work)
    keys.forget()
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
    keys.forget()
    return {"revoked": cid}


@router.post("/telemetry/connections/{connection_id}/key")
async def replace_key(connection_id: str, ctx: Ctx = Depends(require("telemetry:manage"))):
    """A new key for the same connection. The old one stops working at once."""
    cid = _uuid(connection_id)
    _slow_down(ctx)
    key = _new_key()

    def work(conn):
        r = conn.execute("UPDATE telemetry_connections SET token_hash=%s, token_hint=%s, key_changed_at=now() WHERE id=%s AND org_id=%s AND revoked_at IS NULL RETURNING name,environment",
                         (store.digest(key), key[-4:], cid, ctx.org_id)).fetchone()
        if not r:
            raise _bad("Not found.", 404)
        repo.add_audit(conn, ctx.org_id, None, "telemetry_key_replaced", f"Telemetry key replaced: {r['name']} ({r['environment']}), new key ending in {key[-4:]}", actor=ctx.email)
        return r

    r = await _tx(work)
    keys.forget()
    return {"id": cid, "name": r["name"], "key": key}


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
    try:
        begin = _time(start) if start else (_time(end) if end else datetime.now(timezone.utc)) - timedelta(minutes=min(max(minutes, 1), 60 * 24 * 31))
    except OverflowError:  # before the year 1
        raise _bad("The time is out of range.") from None
    if begin >= stop:
        raise _bad("The start must be before the end.")
    if "\x00" in service + environment + source + q:
        raise _bad("Invalid character in a filter.")
    return {"start": begin, "end": stop, "service": service.strip().lower()[:120] or None, "environment": environment.strip().lower()[:40] or None, "source": source or None, "q": q.strip()[:200] or None}


@router.get("/telemetry/map")
def live(environment: str = "", source: str = "", ctx: Ctx = Depends(require("read"))):
    """The company's own platform as it is now: its parts, who calls whom, and where the trouble is."""
    if "\x00" in environment + source:
        raise _bad("Invalid character in a filter.")
    with db.read() as conn:
        return live_map.read(conn, ctx.org_id, environment.strip().lower()[:40], source[:40])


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
