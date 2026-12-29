"""Failure Rehearsal: would AEGIS find the cause, if this service failed tomorrow?

- It takes the normal telemetry of a company, adds a pretend failure to a copy, and lets the unchanged rules of the investigation look at it.
- The copy is a temporary table that hides telemetry_records inside one transaction, and that transaction is always taken back. Stored records,
  incidents and limits do not change, nothing is broken in the company's system, and no AI model is asked.
- Where AEGIS would not find the cause, it tries which missing data would help, by adding that data to the copy as well.
- The dummy shop (rehearsal_demo/) holds recordings of a small shop with invented orders, and recordings of the same shop really broken. With
  them a prediction can be compared with what happened. They are read from files and never stored.
- The last result of each company is kept in memory: after a restart it is asked for again."""
from __future__ import annotations

import gzip
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from . import db
from .intelligence import retrieval, run as runs
from .intelligence.errors import RunError
from .intelligence.scope import EARLIER_MIN, LEAD, Scope
from .rehearsal_model import FIXES, KINDS, LATENCY, REQUESTS, Pretend, Target, book, fixes_for, own_traces, targets, verdict

log = logging.getLogger("aegis.rehearsal")
WINDOW, MIN_REQUESTS, MAX_ROWS, MAX_COPY, MAX_TARGETS = timedelta(minutes=5), 10, 40_000, 150_000, 8
NEEDS = EARLIER_MIN + LEAD + WINDOW
KEPT = 200  # results in memory
FIRST_NEW_ID = 10**15
DEMO = Path(__file__).parent / "rehearsal_demo"
COLS = "id, org_id, connection_id, environment, data_class, kind, service, ts, received_at, trace_id, span_id, parent_span_id, name, body, severity, status, value, duration_ms, series, detail, attributes, issues"
TYPES = ("id bigint, org_id uuid, connection_id uuid, environment text, data_class text, kind text, service text, ts timestamptz, received_at timestamptz, trace_id text, span_id text, parent_span_id text, name text, body text, severity text, "
         "status text, value float8, duration_ms float8, series text, detail jsonb, attributes jsonb, issues text[]")
SERIES = "connection_id, org_id, series, service, name, type, unit, labels"

_pool = ThreadPoolExecutor(1, thread_name_prefix="rehearsal")  # one at a time: the server is small
_lock = threading.Lock()
_last: dict[str, dict] = {}  # company -> newest rehearsal


class Refused(Exception):
    """With a message for the person."""


def forget() -> None:
    with _lock:
        _last.clear()


def last(org: str) -> dict | None:
    with _lock:
        r = _last.get(org)
        return json.loads(json.dumps(r)) if r else None


def demos() -> list[dict]:
    return [{k: d[k] for k in ("id", "name", "text", "recorded")} | {"failures": len(d["failures"])} for d in _index()]


@lru_cache(1)
def _index() -> list[dict]:
    f = DEMO / "index.json"
    return json.loads(f.read_text(encoding="utf8")) if f.exists() else []


def start(org: str, environment: str, source: str, demo: str | None = None, real: bool = False) -> dict | None:
    """None: one is already at work or in line."""
    with _lock:
        if (now := _last.get(org)) and now["state"] == "running":
            return None
        if sum(r["state"] == "running" for r in _last.values()) >= 5:
            return None
        if real:
            if not now or now["state"] != "done" or now["demo"] != demo or not demo:
                return None
            r = now | {"state": "running", "phase": "real", "done": 0, "total": 0, "problem": None}
        else:
            r = {"id": str(uuid.uuid4()), "state": "running", "phase": "pretend", "demo": demo, "environment": environment, "source": source, "at": datetime.now(timezone.utc).isoformat(), "window": None, "requests": 0, "targets": [], "cells": [],
                 "done": 0, "total": 0, "problem": None, "compared": False}
        _last[org] = r
        if len(_last) > KEPT:
            for k in [k for k, v in _last.items() if v["state"] != "running" and k != org][:len(_last) - KEPT]:
                del _last[k]
        out = dict(r)
    _pool.submit(_work, org, r)
    return out


def _work(org: str, r: dict) -> None:
    try:
        (_real if r["phase"] == "real" else _pretend)(org, r)
        end = {"state": "done"}
    except Refused as e:
        end = {"state": "failed", "problem": str(e)}
    except RunError as e:
        end = {"state": "failed", "problem": e.message}
    except Exception:
        log.exception("a rehearsal failed")
        end = {"state": "failed", "problem": "The rehearsal stopped because of a problem on the server. Your stored data did not change. Please try again."}
    if end["state"] == "failed" and r["phase"] == "real":
        end["state"] = "done"  # the predictions are still good
    _say(r, **end)


def _say(r: dict, **new) -> None:
    with _lock:
        r.update(new)


# ---------- the copy ----------

class _Copy:
    """The temporary tables of one transaction. They have the names of the real ones, so the investigation reads them instead. Every write names pg_temp: it can never reach a real table."""

    def __init__(self, conn, org: str, environment: str, source: str):
        self.conn, self.org, self.environment, self.source = conn, org, environment, source
        self.next = FIRST_NEW_ID
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        conn.execute("SELECT set_config('statement_timeout', '20000', true)")
        conn.execute(f"CREATE TEMP TABLE telemetry_records ({TYPES}) ON COMMIT DROP")
        conn.execute("CREATE TEMP TABLE telemetry_series (connection_id uuid, org_id uuid, series text, service text, name text, type text, unit text, labels jsonb) ON COMMIT DROP")

    def add(self, rows: list[dict], series: list[dict] = ()) -> None:
        for n in range(0, len(rows), 2000):
            part = []
            for r in rows[n:n + 2000]:
                if "id" not in r:
                    self.next += 1
                    r = r | {"id": self.next}
                part.append({k: r.get(k) for k in COLS.split(", ")} | {"org_id": self.org, "environment": self.environment, "data_class": self.source, "received_at": r["ts"], "issues": r.get("issues") or []})
            self.conn.execute(f"INSERT INTO pg_temp.telemetry_records ({COLS}) SELECT {COLS} FROM jsonb_to_recordset(%s::jsonb) AS x({TYPES})", (json.dumps(part, default=_text),))
        if series:
            known = {(s["connection_id"], s["series"]): s | {"org_id": self.org} for s in series}
            self.conn.execute(f"INSERT INTO pg_temp.telemetry_series ({SERIES}) SELECT {SERIES} FROM jsonb_to_recordset(%s::jsonb) AS x(connection_id uuid, org_id uuid, series text, service text, name text, type text, unit text, labels jsonb)", (json.dumps(list(known.values()), default=_text),))

    def investigate(self, scope: Scope, change: Pretend | None = None, more: list[dict] = ()) -> dict:
        """What the investigation says. Everything that was changed for it is taken back."""
        out = {}
        with runs._turn, self.conn.transaction(force_rollback=True):  # the same turn as a normal investigation, because of the memory
            if more:
                self.add(more)
            if change:
                self.conn.execute("DELETE FROM pg_temp.telemetry_records WHERE id = ANY(%s)", ([*change.gone, *(r["id"] for r in change.changed)],))
                if change.kind == "down":
                    self.conn.execute("DELETE FROM pg_temp.telemetry_records WHERE service=%s AND ts >= %s AND NOT (kind='metric' AND name='up')", (change.target.name, scope.start))
                self.add([*change.changed, *change.new], change.series)
            evidence = retrieval.read_on(self.conn, self.org, scope, retrieval.Control(runs.RUN_S))
            out, _ = runs._judge(evidence, {"id": "rehearsal"})
        return out


def _text(v):
    return v.isoformat() if isinstance(v, datetime) else str(v)


def _load(conn, scope: Scope) -> tuple[list[dict], dict]:
    """The records of the window that a pretend failure can change, and the last count of each counter before it."""
    names = [*LATENCY, *REQUESTS, "up"]
    rows = conn.execute("""SELECT r.id, r.connection_id::text, r.kind, r.service, r.ts, r.trace_id, r.span_id, r.parent_span_id, r.name, r.body, r.severity, r.status, r.value, r.duration_ms, r.series, r.detail, r.attributes, r.issues, s.type, s.unit,
                                  coalesce(r.attributes->>'span.kind', '') AS kind_
                           FROM telemetry_records r LEFT JOIN telemetry_series s ON s.connection_id=r.connection_id AND s.series=r.series
                           WHERE r.ts >= %s AND r.ts < %s AND (r.kind <> 'metric' OR r.name = ANY(%s)) ORDER BY r.ts, r.id LIMIT %s""", (scope.start, scope.end, names, MAX_ROWS + 1)).fetchall()
    if len(rows) > MAX_ROWS:
        raise Refused("There is too much telemetry in five minutes for a rehearsal on this server. Please try an environment with fewer requests, for example the test environment.")
    before = conn.execute("""SELECT DISTINCT ON (connection_id, series) connection_id::text AS c, series, value, detail FROM telemetry_records WHERE kind='metric' AND name = ANY(%s) AND ts < %s ORDER BY connection_id, series, ts DESC""", (names, scope.start)).fetchall()
    return rows, {(b["c"], b["series"]): (b["detail"] or {}).get("count", b["value"]) or 0 for b in before}


def _company(conn, r: dict, org: str) -> tuple[_Copy, Scope]:
    env, cls = r["environment"], r["source"]
    c = _Copy(conn, org, env, cls)
    key = {"o": org, "e": env, "c": cls}
    where = "org_id=%(o)s AND environment=%(e)s AND data_class=%(c)s"
    # A few seconds are left out: the newest steps may still be on their way.
    end = conn.execute(f"SELECT max(ts) - interval '10 seconds' AS at FROM public.telemetry_records WHERE {where} AND kind='span' AND ts <= now()", key).fetchone()["at"]
    if not end:
        raise Refused("No traces are stored for this environment. A rehearsal needs to see which service calls which: connect your services on the Telemetry page first.")
    scope = _scope(org, env, cls, end - WINDOW, end)
    n = conn.execute(f"""INSERT INTO pg_temp.telemetry_records ({COLS}) SELECT {COLS} FROM public.telemetry_records WHERE {where} AND ts >= %(from)s AND ts < %(to)s LIMIT %(most)s""", key | {"from": scope.earlier, "to": scope.end, "most": MAX_COPY + 1}).rowcount
    if n > MAX_COPY:
        raise Refused("There is too much telemetry in half an hour for a rehearsal on this server. Please try an environment with fewer requests, for example the test environment.")
    conn.execute(f"INSERT INTO pg_temp.telemetry_series ({SERIES}) SELECT {SERIES} FROM public.telemetry_series s WHERE org_id=%(o)s", key)
    return c, scope


def _scope(org: str, env: str, cls: str, start: datetime, end: datetime) -> Scope:
    lead = start - LEAD
    return Scope(org, env, cls, end + timedelta(minutes=5), lead - max(end - start, EARLIER_MIN), lead, start, end, False)


# ---------- the dummy shop ----------

def _recording(name: str) -> dict:
    """One recording. The rows hold a time in milliseconds and leave empty fields out."""
    d = json.loads(gzip.decompress((DEMO / f"{name}.json.gz").read_bytes()))
    at = lambda ms: datetime.fromtimestamp(ms / 1000, timezone.utc)
    d["rows"] = [{"id": n + 1, "connection_id": str(uuid.UUID(int=1))} | r | {"ts": at(r["ts"]), "attributes": r.get("attributes") or {}} for n, r in enumerate(d["rows"])]
    d["series"] = [s | {"connection_id": str(uuid.UUID(int=1))} for s in d["series"]]
    d["start"], d["end"] = at(d["start"]), at(d["end"])
    return d


def _demo(conn, org: str, name: str) -> tuple[_Copy, Scope]:
    d = _recording(name)
    c = _Copy(conn, org, "dummy-shop", "synthetic")
    c.add(d["rows"], d["series"])
    return c, _scope(org, "dummy-shop", "synthetic", d["start"], d["end"])


# ---------- the two phases ----------

def _said(cause: dict | None) -> dict | None:
    return cause and {"service": cause["service"], "failure": cause["failure"], "confidence": cause.get("confidence")}


def _pretend(org: str, r: dict) -> None:
    shop = next((d for d in _index() if d["id"] == r["demo"]), None)
    with db.connect() as conn:
        with conn.transaction(force_rollback=True):
            c, scope = _demo(conn, org, shop["normal"]) if shop else _company(conn, r, org)
            rows, before = _load(conn, scope)
            spans = [x for x in rows if x["kind"] == "span"]
            outside = set(shop["outside"]) if shop else set()
            whom = [t for t in targets(spans, MAX_TARGETS + len(outside)) if t.name not in outside][:MAX_TARGETS]
            requests = sum(s["kind_"] == "server" and not s["parent_span_id"] for s in spans) or len({s["trace_id"] for s in spans})
            if requests < MIN_REQUESTS or not whom:
                raise Refused(f"Only {requests} requests were stored in the last five minutes with data. A rehearsal needs at least {MIN_REQUESTS}.")
            plan = [(t, k) for t in whom for k in KINDS if not (t.database and k == "errors")]
            _say(r, window={"start": scope.start.isoformat(), "end": scope.end.isoformat(), "from": scope.earlier.isoformat()}, requests=requests, total=len(plan) + 1,
                 targets=[{"name": t.name, "hidden": t.hidden, "database": t.database} for t in whom])
            healthy = c.investigate(scope)
            if healthy["problems"] or healthy["answer"] != runs.scoring.NO_FAULT:
                causes = [x["service"] for p in healthy["problems"] for x in p["causes"]]
                raise Refused("The newest telemetry does not look normal" + (f": there may be trouble in {', '.join(dict.fromkeys(causes))}" if causes else ", or there is too little of it") + f". A rehearsal needs {int(NEEDS.total_seconds() // 60)} minutes of normal work.")
            _say(r, done=1)
            known = book(spans)
            for t, kind in plan:
                cell = _cell(c, scope, rows, before, known, t, kind)
                with _lock:
                    r["cells"].append(cell)
                    r["done"] += 1


def _cell(c: _Copy, scope: Scope, rows: list[dict], before: dict, known: dict, t: Target, kind: str) -> dict:
    window = (scope.earlier, scope.start, scope.end)
    first = c.investigate(scope, Pretend(rows, t, kind, known, before=before, window=window))
    result, cause = verdict(t, first)
    fix = sign = None
    if result != "found":
        for tried in fixes_for(t, kind):
            use, now, more, seen = rows, t, [], known
            if "traces" in tried:
                older = c.conn.execute("SELECT id, connection_id::text, kind, service, ts, trace_id, span_id, parent_span_id, name, status, duration_ms, attributes, attributes->>'span.kind' AS kind_ FROM telemetry_records WHERE kind='span' AND ts < %s AND attributes->>'span.kind' IN ('client','producer')", (scope.start,)).fetchall()
                more = own_traces(older, t, known)
                own = own_traces([x for x in rows if x["kind"] == "span"], t, known)
                for n, x in enumerate(own):
                    x["id"] = FIRST_NEW_ID * 2 + n
                use, now, seen = rows + own, Target(t.name), known | {t.name: t.name}
            change = Pretend(use, now, kind, seen, frozenset(tried), before, window)
            if "traces" in tried:  # the added steps are not in the copy yet, changed or not
                change.touched |= {x["id"] for x in own}
            a = c.investigate(scope, change, more)
            if verdict(now, a)[0] == "found":
                fix, sign = list(tried), None
                break
            # No cause yet, but does the page at least show that something is wrong with this service?
            if not sign and not _signs(first, t.name) and (texts := _signs(a, t.name)):
                sign = {"id": tried[0], "text": FIXES[tried[0]], "shows": texts[0]}
    return {"target": t.name, "kind": kind, "verdict": result, "said": _said(cause), "fix": fix and [{"id": f, "text": FIXES[f]} for f in fix], "sign": sign, "sees": next(iter(_signs(first, t.name)), None) if result == "unclear" else None, "real": None}


def _signs(a: dict, service: str) -> list[str]:
    return [o["text"].split(" from ")[0] for o in a["observed"] if o["service"] == service]


def _real(org: str, r: dict) -> None:
    """The recordings of the really broken shop, read by the same investigation. The predictions were made before and do not change."""
    shop = next(d for d in _index() if d["id"] == r["demo"])
    _say(r, total=len(shop["failures"]))
    for f in shop["failures"]:
        with db.connect() as conn:
            with conn.transaction(force_rollback=True):
                c, scope = _demo(conn, org, f["recording"])
                result, cause = verdict(Target(f["target"]), c.investigate(scope))
        with _lock:
            for cell in r["cells"]:
                if (cell["target"], cell["kind"]) == (f["target"], f["kind"]):
                    same = result == cell["verdict"] and (cause or {}).get("service") == (cell["said"] or {}).get("service")
                    cell["real"] = {"what": f["what"], "verdict": result, "said": _said(cause), "same": same}
            r["done"] += 1
    _say(r, compared=True)
