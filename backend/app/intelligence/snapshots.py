"""Saved evidence of telemetry runs. A snapshot is never changed, shortened or deleted to make room: a full store refuses new runs."""
from __future__ import annotations

import hashlib
import json
import logging
import os

from .errors import RunError

log = logging.getLogger("aegis.snapshots")

MAX_ONE = 256 * 1024      # also a rule of the table
NOTICE, STRONG = 0.80, 0.95
SNAPSHOT_LOCK = 22_010    # one save at a time, for all servers: the space is checked and used in one step


def _mb(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default))) * 1024 * 1024
    except ValueError:
        return default * 1024 * 1024


def company_limit() -> int:
    return _mb("AEGIS_SNAPSHOT_MAX_MB", 20)


def total_limit() -> int:
    """All companies together."""
    return _mb("AEGIS_SNAPSHOT_TOTAL_MB", 40)


def _used(conn, org_id: str) -> dict:
    return conn.execute("""SELECT coalesce(sum(bytes) FILTER (WHERE org_id=%s), 0)::bigint AS own, count(*) FILTER (WHERE org_id=%s) AS n, coalesce(sum(bytes), 0)::bigint AS shared
                           FROM investigation_snapshots""", (org_id, org_id)).fetchone()


def _full(own: int, shared: int, need: int) -> RunError | None:
    if own + need > company_limit():
        return RunError(409, "snapshot_storage_full", "The storage for saved evidence of your company is full. Earlier results stay as they are; a new telemetry investigation cannot be saved.")
    if shared + need > total_limit():
        log.warning("snapshots: the common limit is reached (%s of %s bytes used)", shared, total_limit())  # numbers for the operator only
        return RunError(409, "snapshot_storage_full", "The storage of this AEGIS server is full. Earlier results stay as they are; a new telemetry investigation cannot be saved.")
    return None


def check_room(conn, org_id: str) -> None:
    """Before a run: there must be room for the largest possible snapshot."""
    u = _used(conn, org_id)
    if e := _full(u["own"], u["shared"], MAX_ONE):
        raise e


def canonical(content: dict) -> str:
    return json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def save(conn, org_id: str, incident_id: str, investigation_id: str, engine: str, read_at, content: dict) -> dict:
    """In the caller's transaction, after the investigation. The lock lasts until its end, so the sum cannot change in between."""
    text = canonical(content)
    data = text.encode()
    if len(data) > MAX_ONE:
        raise RunError(409, "snapshot_too_large", "The evidence of this run is larger than one snapshot may be. Nothing was saved. Please choose a shorter time window.")
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (SNAPSHOT_LOCK,)).fetchone()
    u = _used(conn, org_id)  # a new statement, so it sees everything saved before the lock was free
    if e := _full(u["own"], u["shared"], len(data)):
        raise e
    share = (u["shared"] + len(data)) / total_limit()
    if share >= NOTICE:
        log.warning("snapshots: %.0f%% of the common storage is used (%s of %s bytes)", share * 100, u["shared"] + len(data), total_limit())
    digest = hashlib.sha256(data).hexdigest()
    conn.execute("INSERT INTO investigation_snapshots (investigation_id,incident_id,org_id,engine,read_at,content,bytes,sha256) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (investigation_id, incident_id, org_id, engine, read_at, text, len(data), digest))
    return {"bytes": len(data), "sha256": digest}


def load(conn, org_id: str, incident_id: str, investigation_id: str) -> dict | None:
    """The checksum is calculated again on every reading."""
    r = conn.execute("SELECT engine,read_at,content,bytes,sha256,created_at FROM investigation_snapshots WHERE investigation_id=%s AND incident_id=%s AND org_id=%s", (investigation_id, incident_id, org_id)).fetchone()
    if not r:
        return None
    ok = hashlib.sha256(r["content"].encode()).hexdigest() == r["sha256"]
    return {"engine": r["engine"], "readAt": r["read_at"].isoformat(), "savedAt": r["created_at"].isoformat(), "bytes": r["bytes"], "sha256": r["sha256"], "checksumOk": ok, "content": json.loads(r["content"]) if ok else None}


def usage(conn, org_id: str) -> dict:
    """Only the company's own numbers. A full common store is said without numbers of others."""
    u, limit = _used(conn, org_id), company_limit()
    shared_full = u["shared"] + MAX_ONE > total_limit()
    room = 0 if shared_full else max(0, (limit - u["own"]) // MAX_ONE)
    share = u["own"] / limit
    level = "full" if room == 0 else "strong-warning" if share >= STRONG else "notice" if share >= NOTICE else "ok"
    text = {"full": "The storage of this AEGIS server is full. New telemetry investigations cannot be saved." if shared_full else "The storage for saved evidence of your company is full. New telemetry investigations cannot be saved.",
            "strong-warning": f"The storage for saved evidence is almost full. Room for at least {room} more investigation(s).", "notice": f"More than 80% of the storage for saved evidence is used. Room for at least {room} more investigation(s).", "ok": None}[level]
    return {"usedBytes": u["own"], "allowedBytes": limit, "snapshots": u["n"], "roomForRuns": room, "serverFull": shared_full,
            "usedPercent": round(share * 100, 1), "level": level, "message": text}
