"""Storing and reading telemetry. Every read takes the company's org_id and filters by it."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from .otlp import hide

ROW = "kind text, service text, ts timestamptz, trace_id text, span_id text, parent_span_id text, name text, body text, severity text, status text, value float8, duration_ms float8, series text, detail jsonb, attributes jsonb, issues text[], resource jsonb, raw jsonb, fingerprint uuid"
COLS = ", ".join(c.split()[0] for c in ROW.split(", "))
# What a record needs on disk, measured before compression. 600 stands for the row itself and its entries in the indexes.
SIZE = "600 + pg_column_size(x.raw) + pg_column_size(x.resource) + pg_column_size(x.attributes) + coalesce(pg_column_size(x.detail), 0) + octet_length(x.body) + octet_length(x.name)"
MAX_POINTS, MAX_CHART_SERIES, MAX_TRACE, MAX_SERVICES, PURGE_ROWS = 20_000, 20, 2000, 300, 5000
STORAGE_LOCK = 21_009  # one writer or cleaner at a time, for all servers: the limits are checked and used in one step


def _env(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


def retention_days() -> int:
    return _env("AEGIS_TELEMETRY_DAYS", 7)


def max_records() -> int:
    """Per company."""
    return _env("AEGIS_TELEMETRY_MAX_RECORDS", 100_000)


def max_bytes() -> int:
    """Per company."""
    return _env("AEGIS_TELEMETRY_MAX_MB", 100) * 1_000_000


def total_bytes() -> int:
    """All companies together: the database is shared with everything else that AEGIS stores."""
    return _env("AEGIS_TELEMETRY_TOTAL_MB", 400) * 1_000_000


def max_series() -> int:
    """Per company."""
    return _env("AEGIS_TELEMETRY_MAX_SERIES", 2000)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------- failures that could not be written when they happened ----------
_lock = threading.Lock()
_waiting: dict[tuple[str, str, str, str], list] = {}  # (org, connection, kind, reason) -> [count, example]


def note_failure(conn_row: dict, kind: str, reason: str, count: int = 1, sample: str = "") -> None:
    """Kept in memory until the next write: used while the database is down, and for refusals that must stay cheap."""
    key = (str(conn_row["org_id"]), str(conn_row["id"]), kind, reason)
    with _lock:
        _waiting.setdefault(key, [0, sample])[0] += count


def _take_waiting(org_id: str) -> list[tuple]:
    with _lock:
        keys = [k for k in _waiting if k[0] == org_id]
        return [(*k, *_waiting.pop(k)) for k in keys]


def write_failures(conn, org_id: str, connection_id: str | None = None, kind: str = "", refused: list[tuple[str, str]] = ()) -> None:
    rows = _take_waiting(org_id)
    counts, first = Counter(r for r, _ in refused), {}
    for reason, sample in refused:
        first.setdefault(reason, sample)
    rows += [(org_id, connection_id, kind, r, n, first[r]) for r, n in sorted(counts.items())]
    if rows:
        rows.sort(key=lambda r: r[1:4])  # always the same order, so that two writers cannot block each other
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO telemetry_failures (org_id,connection_id,hour,kind,reason,count,sample) VALUES (%s,%s,date_trunc('hour', now()),%s,%s,%s,%s)
                   ON CONFLICT (connection_id,hour,kind,reason) DO UPDATE SET count=telemetry_failures.count+EXCLUDED.count, last_at=now()""", rows)


# ---------- keys ----------

def all_keys(conn) -> dict[str, dict]:
    """hash of the key -> connection, for all keys in use and those revoked lately. The keys of a closed company count as revoked until it is opened again."""
    rows = conn.execute("SELECT c.token_hash,c.id,c.org_id,c.name,c.environment,c.data_class,coalesce(c.revoked_at,o.closed_at) AS revoked_at FROM telemetry_connections c JOIN organizations o ON o.id=c.org_id WHERE c.revoked_at IS NULL OR c.revoked_at > now() - interval '7 days'").fetchall()
    return {r.pop("token_hash"): {**r, "id": str(r["id"]), "org_id": str(r["org_id"])} for r in rows}


def lock_connection(conn, token: str) -> dict | None:
    """The connection of this key as it is now. It cannot be revoked or get another key until the transaction ends."""
    r = conn.execute("SELECT c.id,c.org_id,c.name,c.environment,c.data_class,coalesce(c.revoked_at,o.closed_at) AS revoked_at FROM telemetry_connections c JOIN organizations o ON o.id=c.org_id WHERE c.token_hash=%s FOR UPDATE OF c", (digest(token),)).fetchone()
    return r and {**r, "id": str(r["id"]), "org_id": str(r["org_id"])}


# ---------- writing ----------

def _state(conn, org_id: str, kind: str) -> dict:
    """Takes the storage lock, then reads what the limits are compared with."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (STORAGE_LOCK,))
    series = "(SELECT array_agg(connection_id || ' ' || series) FROM telemetry_series WHERE org_id=%(o)s)" if kind == "metric" else "NULL"
    return conn.execute(f"""SELECT (SELECT array_agg(DISTINCT connection_id || ' ' || service) FROM telemetry_sources WHERE org_id=%(o)s) AS services, {series} AS series""", {"o": org_id}).fetchone()


def _limit_names(conn, c: dict, kind: str, rows: list[dict], refused: list) -> list[dict]:
    """Refuses new services and new metric series above the limits. Their names stay in side tables that the storage limits do not count."""
    state = _state(conn, c["org_id"], kind)
    services, known, kept, seen = set(state["services"] or ()), set(state["series"] or ()), [], {}
    for r in rows:
        s = f"{c['id']} {r['service']}"
        if s not in services:
            if len(services) >= MAX_SERVICES:
                refused.append(("too_many_services", r["service"]))
                continue
            services.add(s)
        if kind == "metric":
            s = f"{c['id']} {r['series']}"
            if s not in known:
                if len(known) >= max_series():
                    refused.append(("too_many_series", f"{r['name']} {json.dumps(r['attributes'])}"[:600]))
                    continue
                known.add(s)
            seen[r["series"]] = r
        kept.append(r)
    if seen:
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO telemetry_series (connection_id,series,org_id,service,name,type,unit,labels) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (connection_id,series) DO UPDATE SET last_seen=now()""",
                [(c["id"], s, c["org_id"], r["service"], r["name"], r["type"], r["unit"], json.dumps(r["attributes"])) for s, r in sorted(seen.items())])
    return kept


def _insert(conn, c: dict, rows: list[dict]) -> dict:
    """Stores the records that are new and still fit, in the order they came. One statement, under the storage lock: the limits cannot be passed."""
    data = json.dumps([r | {"n": n} for n, r in enumerate(rows)], default=lambda d: d.isoformat(), ensure_ascii=False)
    cols = ", ".join(f"x.{k}" for k in COLS.split(", "))
    return conn.execute(
        f"""WITH sent AS (SELECT DISTINCT ON (x.fingerprint) x.n, {cols}, {SIZE} AS size_bytes FROM jsonb_to_recordset(%(data)s::jsonb) AS x(n int, {ROW}) ORDER BY x.fingerprint, x.n),
            new AS (SELECT s.*, count(*) OVER w AS records, sum(size_bytes) OVER w AS bytes FROM sent s
                    WHERE NOT EXISTS (SELECT 1 FROM telemetry_records t WHERE t.connection_id=%(id)s AND t.fingerprint=s.fingerprint) WINDOW w AS (ORDER BY n)),
            room AS (SELECT %(max_records)s - coalesce(max(records) FILTER (WHERE org_id=%(org)s), 0) AS records, %(max_bytes)s - coalesce(max(bytes) FILTER (WHERE org_id=%(org)s), 0) AS bytes,
                            %(total)s - coalesce(sum(bytes), 0) AS shared FROM telemetry_usage),
            done AS (INSERT INTO telemetry_records (org_id,connection_id,environment,data_class,size_bytes,{COLS})
                     SELECT %(org)s,%(id)s,%(env)s,%(cls)s,size_bytes,{COLS} FROM new WHERE records <= (SELECT records FROM room) AND bytes <= (SELECT least(bytes, shared) FROM room) ORDER BY n
                     RETURNING service)
            SELECT coalesce((SELECT array_agg(service) FROM done), '{{}}') AS stored,
                   coalesce((SELECT array_agg(n) FROM new WHERE records > (SELECT records FROM room) OR bytes > (SELECT bytes FROM room)), '{{}}') AS over,
                   coalesce((SELECT array_agg(n) FROM new WHERE records <= (SELECT records FROM room) AND bytes <= (SELECT bytes FROM room) AND bytes > (SELECT shared FROM room)), '{{}}') AS over_shared""",
        {"data": data, "id": c["id"], "org": c["org_id"], "env": c["environment"], "cls": c["data_class"], "max_records": max_records(), "max_bytes": max_bytes(), "total": total_bytes()}).fetchone()


def save(conn, c: dict, kind: str, rows: list[dict], refused: list[tuple[str, str]]) -> dict:
    """`c` must be the locked connection row. Returns how many records were stored, repeated and refused."""
    refused = list(refused)
    rows = _limit_names(conn, c, kind, rows, refused) if rows else []
    stored: Counter = Counter()
    late: list[tuple[str, str]] = []
    if rows:
        got = _insert(conn, c, rows)
        stored.update(got["stored"])
        if (out := got["over"] + got["over_shared"]) and purge(conn, c["org_id"] if got["over"] else None):  # expired records must not keep new ones out
            got = _insert(conn, c, [rows[n] for n in sorted(out)]) | {"tried": sorted(out)}
            stored.update(got["stored"])
        tried = got.get("tried")
        over = [(tried[n] if tried else n, reason) for reason, ns in (("storage_full", got["over"]), ("storage_shared_full", got["over_shared"])) for n in ns]
        late = [(reason, "") for _, reason in over]
        gone = {n for n, _ in over}
        rows = [r for n, r in enumerate(rows) if n not in gone]
    sent = defaultdict(list)
    for r in rows:
        sent[r["service"]].append(r["ts"])
    if sent:
        conn.execute("UPDATE telemetry_connections SET last_received_at=now() WHERE id=%s", (c["id"],))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO telemetry_sources (connection_id,service,kind,org_id,accepted,duplicates,last_event_at) VALUES (%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (connection_id,service,kind) DO UPDATE SET accepted=telemetry_sources.accepted+EXCLUDED.accepted, duplicates=telemetry_sources.duplicates+EXCLUDED.duplicates,
                     last_received_at=now(), last_event_at=greatest(telemetry_sources.last_event_at, EXCLUDED.last_event_at)""",
                [(c["id"], s, kind, c["org_id"], stored[s], len(ts) - stored[s], max(ts)) for s, ts in sorted(sent.items())])
    write_failures(conn, c["org_id"], c["id"], kind, refused + late)
    n = stored.total()
    return {"stored": n, "duplicates": len(rows) - n, "refused": len(refused) + len(late), "full": len(late), "reasons": sorted({r for r, _ in refused + late})}


# ---------- cleaning ----------
_last_purge = 0.0


def purge_due() -> bool:
    global _last_purge
    with _lock:
        if _last_purge and time.monotonic() - _last_purge < 600:
            return False
        _last_purge = time.monotonic()
        return True


def purge(conn, org_id: str | None = None) -> int:
    """Deletes telemetry received longer ago than the retention time, at most PURGE_ROWS records at once. Touches only the telemetry tables.
    What it frees is subtracted from the company's usage in the same transaction."""
    old = datetime.now(timezone.utc) - timedelta(days=retention_days())
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (STORAGE_LOCK,))
    n = conn.execute(
        """WITH gone AS (DELETE FROM telemetry_records WHERE id IN (SELECT id FROM telemetry_records WHERE received_at < %s AND (%s::uuid IS NULL OR org_id=%s) ORDER BY received_at LIMIT %s) RETURNING 1)
           SELECT count(*) AS n FROM gone""", (old, org_id, org_id, PURGE_ROWS)).fetchone()["n"]
    if org_id is None:
        conn.execute("DELETE FROM telemetry_series WHERE last_seen < %s", (old,))
        conn.execute("DELETE FROM telemetry_sources WHERE last_received_at < %s", (old,))
        conn.execute("DELETE FROM telemetry_failures WHERE hour < %s", (old,))
    return n


# ---------- reading ----------

def _where(org_id: str, kind: str, f: dict) -> tuple[str, list]:
    sql, args = ["org_id=%s", "kind=%s", "ts >= %s", "ts <= %s"], [org_id, kind, f["start"], f["end"]]
    for key, col in (("service", "service"), ("environment", "environment"), ("source", "data_class"), ("trace_id", "trace_id"), ("name", "name")):
        if f.get(key):
            sql.append(f"{col}=%s")
            args.append(f[key])
    if f.get("levels"):
        sql.append("severity = ANY(%s)")
        args.append(f["levels"])
    if f.get("q"):  # searches the redacted text only, so a search cannot be used to guess a hidden value
        like = "%" + f["q"].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sql.append("(body ILIKE %s OR name ILIKE %s OR attributes::text ILIKE %s)")
        args += [like] * 3
    return " AND ".join(sql), args


def public(r: dict) -> dict:
    out = {"id": r["id"], "kind": r["kind"], "service": r["service"], "environment": r["environment"], "source": r["data_class"], "at": r["ts"].isoformat(), "receivedAt": r["received_at"].isoformat(),
           "traceId": r["trace_id"], "spanId": r["span_id"], "attributes": r["attributes"], "issues": r["issues"]}
    if r["kind"] == "log":
        out |= {"level": r["severity"], "text": r["body"]}
    if r["kind"] == "span":
        out |= {"parentSpanId": r["parent_span_id"], "name": r["name"], "status": r["status"], "durationMs": r["duration_ms"]}
    if r["kind"] == "metric":
        out |= {"name": r["name"], "value": r["value"], "detail": r["detail"]}
    return out


_LIST = "id,kind,service,environment,data_class,ts,received_at,trace_id,span_id,parent_span_id,name,body,severity,status,value,duration_ms,detail,attributes,issues"


def logs(conn, org_id: str, f: dict, limit: int, before: tuple[datetime, int] | None) -> dict:
    where, args = _where(org_id, "log", f)
    if before:
        where += " AND (ts, id) < (%s, %s)"
        args += before
    rows = conn.execute(f"SELECT {_LIST} FROM telemetry_records WHERE {where} ORDER BY ts DESC, id DESC LIMIT %s", (*args, limit + 1)).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    return {"logs": [public(r) for r in rows], "next": f"{rows[-1]['ts'].isoformat()}|{rows[-1]['id']}" if more else None}


def record(conn, org_id: str, record_id: int) -> dict | None:
    """One record with what was received. Secrets were replaced before it was stored; hiding them again covers rules added later."""
    r = conn.execute(f"SELECT {_LIST},resource,raw,fingerprint FROM telemetry_records WHERE org_id=%s AND id=%s", (org_id, record_id)).fetchone()
    if not r:
        return None
    received = {"resource": r["resource"], **r["raw"]}
    shown = hide(received)
    return {**public(r), "received": shown, "secretsHidden": "secrets_hidden" in r["issues"] or shown != received}


def metric_names(conn, org_id: str, f: dict) -> list[dict]:
    rows = conn.execute(
        """SELECT s.name, s.type, s.unit, count(*) AS series, array_agg(DISTINCT s.service ORDER BY s.service) AS services, max(s.last_seen) AS last_seen
           FROM telemetry_series s JOIN telemetry_connections c ON c.id=s.connection_id AND c.org_id=s.org_id
           WHERE s.org_id=%s AND (%s::text IS NULL OR s.service=%s) AND (%s::text IS NULL OR c.environment=%s) AND (%s::text IS NULL OR c.data_class=%s)
           GROUP BY s.name, s.type, s.unit ORDER BY s.name LIMIT 1000""",
        (org_id, *[v for k in ("service", "environment", "source") for v in (f.get(k), f.get(k))])).fetchall()
    return [{"name": r["name"], "type": r["type"], "unit": r["unit"], "series": r["series"], "services": r["services"], "lastSeen": r["last_seen"].isoformat()} for r in rows]


def quantile(q: float, bounds: list[float], counts: list[float]) -> float | None:
    """Same estimate as Prometheus: linear inside the bucket; the last bound when it falls into the open bucket."""
    total = sum(counts)
    if total <= 0 or not bounds:
        return None
    want, seen = q * total, 0.0
    for i, c in enumerate(counts):
        if c and seen + c >= want:
            if i >= len(bounds):
                return bounds[-1]
            low = bounds[i - 1] if i else min(0.0, bounds[0])
            return low + (bounds[i] - low) * (want - seen) / c
        seen += c
    return bounds[-1]


def points(type_: str, rows: list[dict]) -> list[dict]:
    """Points in time order. Counters become a rate per second between two readings; a counter that restarted counts from zero again."""
    rows = sorted(rows, key=lambda r: r["ts"])
    if type_ in ("gauge", "delta"):
        return [{"at": r["ts"].isoformat(), "value": r["value"]} for r in rows]
    out, prev = [], None
    for r in rows:
        d = r["detail"] or {}
        if type_ == "histogram_delta":
            step, gap = d, None
        elif prev is None or (gap := (r["ts"] - prev["ts"]).total_seconds()) <= 0:
            if prev is None:
                prev = r
            continue
        elif type_ == "counter":
            up = r["value"] - prev["value"]
            out.append({"at": r["ts"].isoformat(), "value": (up if up >= 0 else r["value"]) / gap})
            prev = r
            continue
        else:
            p = prev["detail"] or {}
            fresh = d["count"] < p["count"] or d.get("bounds") != p.get("bounds")
            step = d if fresh else {"count": d["count"] - p["count"], "sum": d["sum"] - p["sum"], "bounds": d.get("bounds"), "buckets": [a - b for a, b in zip(d.get("buckets") or [], p.get("buckets") or [])]}
        n = step["count"]
        out.append({"at": r["ts"].isoformat(), "value": step["sum"] / n if n else None, "p95": quantile(0.95, step.get("bounds") or [], step.get("buckets") or []), "perSecond": n / gap if gap else None})
        prev = r
    return out


SHOWN_AS = {"gauge": "value", "counter": "rate per second", "delta": "amount per interval", "histogram": "average and p95 per interval", "histogram_delta": "average and p95 per interval", "summary": "average per interval"}


def metric_series(conn, org_id: str, f: dict) -> dict:
    where, args = _where(org_id, "metric", f)
    rows = conn.execute(f"SELECT connection_id,series,service,environment,data_class,ts,value,detail,attributes FROM telemetry_records WHERE {where} ORDER BY ts DESC LIMIT %s", (*args, MAX_POINTS + 1)).fetchall()
    cut, rows = len(rows) > MAX_POINTS, rows[:MAX_POINTS]
    meta = {(str(r["connection_id"]), r["series"]): r for r in conn.execute("SELECT connection_id,series,type,unit FROM telemetry_series WHERE org_id=%s AND name=%s", (org_id, f["name"])).fetchall()}
    groups: dict = defaultdict(list)
    for r in rows:
        groups[(str(r["connection_id"]), r["series"])].append(r)
    keys = sorted(groups, key=lambda k: (groups[k][0]["service"], json.dumps(groups[k][0]["attributes"], sort_keys=True)))
    out = []
    for k in keys[:MAX_CHART_SERIES]:
        first, m = groups[k][0], meta.get(k) or {"type": "gauge", "unit": ""}
        out.append({"service": first["service"], "environment": first["environment"], "source": first["data_class"], "labels": first["attributes"], "type": m["type"], "unit": m["unit"], "shownAs": SHOWN_AS[m["type"]],
                    "readings": len(groups[k]), "lastAt": first["ts"].isoformat(), "points": points(m["type"], groups[k])})
    return {"name": f["name"], "series": out, "totalSeries": len(groups), "shortened": cut or len(groups) > MAX_CHART_SERIES}


def traces(conn, org_id: str, f: dict, errors: bool, min_ms: float, limit: int) -> list[dict]:
    where, args = _where(org_id, "span", {k: v for k, v in f.items() if k not in ("service", "q")})
    having, more = ["true"], []
    if f.get("service"):
        having.append("bool_or(service=%s)")
        more.append(f["service"])
    if f.get("q"):
        having.append("bool_or(position(lower(%s) in lower(name)) > 0)")
        more.append(f["q"])
    if errors:
        having.append("bool_or(status='error')")
    if min_ms:
        having.append("extract(epoch FROM max(ts + coalesce(duration_ms,0) * interval '1 millisecond') - min(ts)) * 1000 >= %s")
        more.append(min_ms)
    rows = conn.execute(
        f"""SELECT trace_id, environment, data_class, min(ts) AS start, count(*) AS spans, count(*) FILTER (WHERE status='error') AS errors, array_agg(DISTINCT service ORDER BY service) AS services,
                   extract(epoch FROM max(ts + coalesce(duration_ms,0) * interval '1 millisecond') - min(ts))::float8 * 1000 AS ms,
                   (array_agg(name ORDER BY parent_span_id IS NOT NULL, ts))[1] AS root, (array_agg(service ORDER BY parent_span_id IS NOT NULL, ts))[1] AS root_service
            FROM telemetry_records WHERE {where} GROUP BY trace_id, environment, data_class HAVING {' AND '.join(having)} ORDER BY start DESC LIMIT %s""", (*args, *more, limit)).fetchall()
    return [{"traceId": r["trace_id"], "environment": r["environment"], "source": r["data_class"], "at": r["start"].isoformat(), "spans": r["spans"], "errors": r["errors"], "services": r["services"], "durationMs": round(r["ms"], 3), "name": r["root"], "service": r["root_service"]} for r in rows]


def trace(conn, org_id: str, trace_id: str) -> dict | None:
    rows = conn.execute(f"SELECT {_LIST} FROM telemetry_records WHERE org_id=%s AND trace_id=%s ORDER BY ts, id LIMIT %s", (org_id, trace_id, MAX_TRACE)).fetchall()
    if not rows:
        return None
    return {"traceId": trace_id, "spans": tree([public(r) for r in rows if r["kind"] == "span"]), "logs": [public(r) for r in rows if r["kind"] == "log"], "shortened": len(rows) == MAX_TRACE}


def tree(spans: list[dict]) -> list[dict]:
    """Spans in calling order with their depth. A span whose parent was never received starts its own branch and says so."""
    ids, kids, seen, out = {s["spanId"] for s in spans}, defaultdict(list), set(), []
    for s in spans:
        kids[s["parentSpanId"] if s["parentSpanId"] in ids else None].append(s)

    def walk(start: list[dict]) -> None:
        stack = [(s, 0) for s in reversed(start)]
        while stack:
            s, depth = stack.pop()
            if s["id"] in seen:
                continue
            seen.add(s["id"])
            out.append({**s, "depth": depth, "parentMissing": bool(s["parentSpanId"]) and s["parentSpanId"] not in ids})
            stack += [(k, depth + 1) for k in reversed(kids.get(s["spanId"], []))]

    walk(kids[None])
    walk([s for s in spans if s["id"] not in seen])  # spans that name each other as parent
    return out


def _usage(conn, org_id: str) -> dict:
    return conn.execute("SELECT coalesce(max(records) FILTER (WHERE org_id=%s), 0) AS records, coalesce(max(bytes) FILTER (WHERE org_id=%s), 0) AS bytes, coalesce(sum(bytes), 0) AS shared FROM telemetry_usage", (org_id, org_id)).fetchone()


def _full(use: dict) -> tuple[bool, bool]:
    """The company's own storage, and the storage of all companies together."""
    return use["records"] >= max_records() or use["bytes"] >= 0.99 * max_bytes(), use["shared"] >= 0.99 * total_bytes()


def is_full(conn, org_id: str) -> bool:
    return any(_full(_usage(conn, org_id)))


def overview(conn, org_id: str) -> dict:
    write_failures(conn, org_id)
    conns = conn.execute("SELECT id,name,environment,data_class,token_hint,created_by,created_at,key_changed_at,last_received_at,revoked_at FROM telemetry_connections WHERE org_id=%s ORDER BY created_at DESC", (org_id,)).fetchall()
    src = conn.execute("SELECT connection_id,service,kind,accepted,duplicates,last_received_at,last_event_at FROM telemetry_sources WHERE org_id=%s ORDER BY service,kind", (org_id,)).fetchall()
    fail = conn.execute(
        """SELECT connection_id,kind,reason,sum(count)::bigint AS count,max(last_at) AS last_at,(array_agg(sample ORDER BY hour DESC))[1] AS sample
           FROM telemetry_failures WHERE org_id=%s AND hour >= now() - interval '25 hours' GROUP BY connection_id,kind,reason ORDER BY max(last_at) DESC LIMIT 100""", (org_id,)).fetchall()
    up = conn.execute(
        """SELECT DISTINCT ON (connection_id,service) connection_id,service,value,ts FROM telemetry_records
           WHERE org_id=%s AND kind='metric' AND name='up' AND ts > now() - interval '15 minutes' ORDER BY connection_id,service,ts DESC""", (org_id,)).fetchall()
    use = _usage(conn, org_id)
    now = datetime.now(timezone.utc)
    health = {(r["connection_id"], r["service"]): r for r in up}
    last = {c["id"]: c["last_received_at"] for c in conns if c["last_received_at"]}

    def state(c: dict) -> str:
        if c["revoked_at"]:
            return "revoked"
        at = last.get(c["id"])
        return "waiting" if at is None else "receiving" if now - at < timedelta(minutes=5) else "silent"

    services: dict = {}
    for r in src:
        s = services.setdefault((r["connection_id"], r["service"]), {"connectionId": str(r["connection_id"]), "service": r["service"], "kinds": {}})
        s["kinds"][r["kind"]] = {"stored": r["accepted"], "duplicates": r["duplicates"], "lastReceivedAt": r["last_received_at"].isoformat(), "lastEventAt": r["last_event_at"].isoformat() if r["last_event_at"] else None}
        u = health.get((r["connection_id"], r["service"]))
        s["up"] = None if u is None else u["value"] == 1
    return {
        "connections": [{"id": str(c["id"]), "name": c["name"], "environment": c["environment"], "source": c["data_class"], "keyHint": c["token_hint"], "createdBy": c["created_by"], "createdAt": c["created_at"].isoformat(), "keyChangedAt": c["key_changed_at"].isoformat(),
                         "status": state(c), "lastReceivedAt": last[c["id"]].isoformat() if c["id"] in last else None} for c in conns],
        "services": list(services.values()),
        "failures": [{"connectionId": str(r["connection_id"]), "kind": r["kind"], "reason": r["reason"], "count": r["count"], "lastAt": r["last_at"].isoformat(), "example": r["sample"]} for r in fail],
        "limits": {"days": retention_days(), "records": max_records(), "bytes": max_bytes(), "series": max_series()},
        "usage": {"records": use["records"], "bytes": use["bytes"]},
        "full": _full(use)[0],
        "sharedFull": _full(use)[1],
    }
