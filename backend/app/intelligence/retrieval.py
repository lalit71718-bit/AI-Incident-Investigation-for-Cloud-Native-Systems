"""Reads the telemetry of one incident. The only part of the investigation that touches telemetry_records.

- Company, environment, kind of data and time are in every query (RANGE). The company comes from the caller's session.
- Questions that do not need each other's answer are sent together (together()): a distant database is asked four times, not twenty.
- One read-only transaction in which the data stands still: everything that arrives meanwhile is left out of all parts.
- Counts and shares are calculated by the database over all stored records. Only what is shown (traces, log lines) is a selection, in a
  fixed order. If the calculation takes too long, the run stops; there is no answer from a part of the data."""
from __future__ import annotations

import hashlib
import re
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta

import psycopg

from .. import db
from ..otlp import hide
from ..telemetry_store import quantile, retention_days
from . import facts
from .errors import RunError
from .evidence import (
    Began, Call, Chain, Coverage, Ended, EvidenceSet, Gap, Latency, LogLine, LogPattern, Reading, Ref, Release, RequestCoverage, Requests, Shortened, Share, Span, Steps, Trace, TraceCount, TraceFacts, TracePattern,
)
from .scope import Scope, build

QUERY_S, READ_S = 5, 15
MAX_SERVICES, MAX_SPANS, MAX_LINES, MAX_POINTS, MAX_SERIES, MAX_ROWS = 100, 500, 2000, 20_000, 500, 50_000
OPENED = {"failed": 100, "slow": 50, "normal": 50}
MAX_OPENED_SPANS = 20_000  # of all opened traces together, so that showing examples can never use up the rows of a run
MAX_PATTERNS, TEXT, EXAMPLES = 500, 500, 20
MAX_RELEASES, DIFF = 20, 3000
SIGNALS = {"log": "logs", "metric": "metrics", "span": "traces"}

METRICS = {  # name -> what it measures. The first name of a measure that a service sends is used.
    "up": "health",
    "process_cpu_seconds_total": "cpu", "container_cpu_usage_seconds_total": "cpu", "process.cpu.time": "cpu", "container.cpu.time": "cpu", "process_cpu_time_seconds_total": "cpu", "container.cpu.usage": "cpu",
    "process_memory_utilization_ratio": "memory", "container_memory_utilization_ratio": "memory", "container.memory.utilization": "memory", "process.memory.utilization": "memory",
    "db_client_connections": "connections", "db.client.connection.count": "connections", "db.client.connections.usage": "connections", "db_client_connection_count": "connections",
    "http_requests_total": "requests", "http_server_requests_total": "requests",
    "http_request_duration_seconds": "latency", "http_server_request_duration_seconds": "latency", "http.server.request.duration": "latency", "http.server.duration": "latency",
}
RANK = {n: i for i, n in enumerate(METRICS)}

RANGE = "r.org_id=%(org)s AND r.environment=%(env)s AND r.data_class=%(cls)s AND r.ts >= %(earlier)s AND r.ts < %(end)s"
WINDOW = "CASE WHEN r.ts < %(lead)s THEN 'earlier' WHEN r.ts < %(start)s THEN 'lead' ELSE 'incident' END"
CODE = "coalesce(r.attributes->>'http.response.status_code', r.attributes->>'http.status_code')"
FAILED = f"(coalesce({CODE}, '') NOT LIKE '4__' AND (r.status='error' OR coalesce({CODE}, '') LIKE '5__'))"
PEER = "coalesce(r.attributes->>'peer.service', r.attributes->>'server.address', substring(coalesce(r.attributes->>'url.full', r.attributes->>'http.url') FROM '^[a-z]+://([^/:?#@]+)'))"
OWN_TIME = "NOT ('timestamp_is_arrival_time' = ANY(r.issues))"
REF = "count(*) AS n, (array_agg(r.id ORDER BY r.id))[1:20] AS ids, encode(sha256(convert_to(string_agg(r.id::text, ',' ORDER BY r.id), 'UTF8')), 'hex') AS sha"
LABEL_CODE = "coalesce(r.attributes->>'http.response.status_code', r.attributes->>'http.status_code', r.attributes->>'status_code', r.attributes->>'code', '')"
# Numbers and ids replaced: a whole UUID first, then every word that holds a digit.
PATTERN = r"regexp_replace(regexp_replace(left(r.body, 500), '\m[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\M', '#', 'g'), '\m\w*\d\w*\M', '#', 'g')"


class Stopped(Exception):
    """The person closed the page."""


class Control:
    """The clock of one run, and the way to stop it from another thread."""

    def __init__(self, seconds: float):
        self.ends = time.monotonic() + seconds
        self.stopped = False
        self.cancelled = False
        self._conn = None
        self._lock = threading.Lock()

    def check(self) -> None:
        if self.stopped:
            raise Stopped
        if time.monotonic() > self.ends:
            raise too_slow()

    def stop(self) -> None:
        self.stopped = True
        self.cancel()

    def cancel(self) -> None:
        """Ends the running query, and with it the reading."""
        with self._lock:
            if self._conn is not None:
                self.cancelled = True
                try:
                    self._conn.cancel_safe(timeout=2)
                except psycopg.Error:
                    pass  # then the query ends by its own time limit

    def reading(self, conn) -> None:
        with self._lock:
            if self.stopped:
                raise Stopped
            self._conn = conn

    def done(self) -> None:
        with self._lock:
            if self.cancelled and self._conn is not None:
                self._conn.close()  # a late cancel must not hit whoever gets this connection next
            self._conn = None


def too_slow() -> RunError:
    return RunError(504, "too_slow", "The investigation took too long and was stopped, without a result. Please choose a shorter time window.")


class _Reader:
    def __init__(self, conn, control: Control):
        self.conn, self.control, self.rows, self.args = conn, control, 0, {}
        self.ends = time.monotonic() + READ_S

    def all(self, sql: str, **more) -> list[dict]:
        return self.together((sql, more))[0]

    def together(self, *questions: tuple[str, dict]) -> list[list[dict]]:
        """Sent in one go. Each query has its own time limit; read() ends all of them when the reading takes too long."""
        self.control.check()
        left = min(QUERY_S, self.ends - time.monotonic(), self.control.ends - time.monotonic())
        if left <= 0:
            raise too_slow()
        self.conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(max(1, int(left * 1000))),))
        cursors = [self.conn.execute(f"SELECT * FROM ({sql}) limited LIMIT {MAX_ROWS - self.rows + 1}", self.args | more) for sql, more in questions]
        out = [c.fetchall() for c in cursors]
        self.rows += sum(map(len, out))
        if self.rows > MAX_ROWS:
            raise RunError(409, "too_much_data", f"This window holds more than one investigation may read ({MAX_ROWS:,} result rows). Please choose a shorter time window.")
        return out


def read(org_id: str, incident_scope: dict | Scope, control: Control) -> EvidenceSet:
    """With the scope of an incident, or with finished windows (the automatic detection). The connection goes back before anything is calculated from the result."""
    try:
        with db.connect() as conn:
            control.reading(conn)
            limit = threading.Timer(READ_S, control.cancel)
            limit.daemon = True
            limit.start()
            try:
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                return read_on(conn, org_id, incident_scope, control)
            finally:
                limit.cancel()
                control.done()
    except psycopg.errors.QueryCanceled:
        raise (Stopped() if control.stopped else too_slow()) from None
    except psycopg.Error:
        if control.stopped:
            raise Stopped from None
        if control.cancelled:
            raise too_slow() from None
        raise


def read_on(conn, org_id: str, incident_scope: dict | Scope, control: Control) -> EvidenceSet:
    """The reading inside a transaction that the caller opened. The failure rehearsal reads its temporary copy this way."""
    # Right after a large intake PostgreSQL has no statistics yet, expects a handful of rows and compares every row with every
    # other one: measured with 60,000 spans, over 5 s instead of 0.2 s. Applies to this transaction only.
    conn.execute("SET LOCAL enable_nestloop = off")
    # A merge join can do the same inside one long trace: it matched only the trace, not the step (600 steps: 35 million pairs).
    conn.execute("SET LOCAL enable_mergejoin = off")
    # For the same reason it can think a query is worth compiling first. Measured: over 5 s of compiling for a query of 0.2 s.
    conn.execute("SET LOCAL jit = off")
    return _read(_Reader(conn, control), org_id, incident_scope)


def _ref(r: dict) -> Ref:
    return Ref(r["n"], tuple(r["ids"]), r["sha"])


def _read(q: _Reader, org_id: str, incident_scope: dict | Scope) -> EvidenceSet:
    scope = incident_scope if isinstance(incident_scope, Scope) else build(org_id, incident_scope, q.conn.execute("SELECT now() AS at").fetchone()["at"])
    q.args = {"org": org_id, "env": scope.environment, "cls": scope.data_class, "earlier": scope.earlier, "lead": scope.lead, "start": scope.start, "end": scope.end, "names": list(METRICS)}
    shortened: list[Shortened] = []

    counted, usual = q.together(
        (f"""SELECT r.service, r.kind, {WINDOW} AS win, count(*) AS n, min(r.ts) AS first, max(r.ts) AS last, count(*) FILTER (WHERE NOT ({OWN_TIME})) AS arrival,
                    count(*) FILTER (WHERE r.received_at > now() - interval '2 minutes') AS recent
             FROM telemetry_records r WHERE {RANGE} GROUP BY 1, 2, 3""", {}),
        ("""SELECT DISTINCT s.service, s.kind FROM telemetry_sources s JOIN telemetry_connections c ON c.id=s.connection_id AND c.org_id=s.org_id
            WHERE s.org_id=%(org)s AND c.environment=%(env)s AND c.data_class=%(cls)s""", {}))
    expired = _expired(scope, counted)
    size: dict[str, int] = defaultdict(int)
    for r in usual:
        size[r["service"]] += 0
    for r in counted:
        size[r["service"]] += r["n"]
    services = tuple(sorted(sorted(size, key=lambda s: (-size[s], s))[:MAX_SERVICES]))
    if len(size) > len(services):
        shortened.append(Shortened("services", len(services), len(size)))
    q.args["services"] = list(services)

    in_spans, in_counters, series, in_gaps, chosen, patterns, lines, counts, releases = q.together(
        SPAN_REQUESTS, COUNTER_REQUESTS, SERIES, _gaps_question(scope), (CHOSEN, OPENED), PATTERNS, (LINES, {"half": MAX_LINES // 2}), (facts.query(STEPS), {"known": list(size), "unreachable": facts.UNREACHABLE}), RELEASES)
    requests = _span_requests(in_spans) + _counter_requests(in_counters)
    take, unknown, cut = _wanted(series)
    shortened += cut
    trace_counts, open_, cut = _chosen(chosen[0])
    shortened += cut
    points, spans = q.together((POINTS, {"c": [r["connection_id"] for r in take], "s": [r["series"] for r in take]}), (OPENED_SPANS, {"ids": [c["trace_id"] for c in open_]}))
    readings, by_minute, latency = _metrics(points)
    requests += by_minute
    gaps = _gaps(in_gaps)
    patterns, lines, cut = _logs(patterns, lines)
    shortened += cut
    return EvidenceSet(
        scope=scope, records=sum(r["n"] for r in counted), recent=sum(r["recent"] for r in counted), services=services,
        requests=tuple(sorted(requests, key=lambda r: (r.minute, r.service, r.source, r.window))), readings=readings, unknown_metrics=unknown,
        trace_counts=trace_counts, traces=_open(open_, spans), log_patterns=patterns, log_lines=lines, coverage=_coverage(scope, services, counted, usual, gaps, expired, shortened), gaps=gaps,
        expired=tuple(expired), request_coverage=_request_coverage(requests), shortened=tuple(shortened), rows=q.rows, latency=latency, facts=_facts(counts[0]), releases=_releases(releases))


# ---------- what is there and what is not ----------

def _expired(scope: Scope, counted: list[dict]) -> list[str]:
    """Windows that began before the storage time. Records are deleted by their arrival, so old data that arrived lately can still be complete."""
    horizon, out = scope.read_at - timedelta(days=retention_days()), []
    for name, start, end in scope.windows():
        first = min((r["first"] for r in counted if r["win"] == name), default=None)
        if start < horizon and (first is None or first - start > timedelta(minutes=1)):
            out.append(name)
            if name == "incident" and first is None and end < horizon:
                raise RunError(409, "telemetry_expired", f"The telemetry of this incident is no longer stored. AEGIS keeps it for {retention_days()} days.")
    return out


def _coverage(scope: Scope, services, counted, usual, gaps, expired, shortened) -> tuple[Coverage, ...]:
    have = {(r["service"], r["kind"], r["win"]): r for r in counted}
    known = {(r["service"], r["kind"]) for r in usual} | {(r["service"], r["kind"]) for r in counted}
    cut = {"log": any(s.what == "error log lines" for s in shortened), "metric": any(s.what == "metric points" for s in shortened), "span": False}  # counts of traces are never cut
    out = []
    for s in services:
        for kind, signal in SIGNALS.items():
            for name, start, end in scope.windows():
                r = have.get((s, kind, name))
                if r is None:
                    status = "no longer stored" if name in expired and (s, kind) in known else "missing"
                elif kind == "metric" and any(g.service == s and g.start < end and g.end > start for g in gaps):
                    status = "gap"
                else:
                    status = "shortened" if cut[kind] else "present"
                out.append(Coverage(s, signal, name, status, r["n"] if r else 0, r["first"] if r else None, r["last"] if r else None, r["arrival"] if r else 0, (s, kind) in known))
    return tuple(out)


def _gaps_question(scope: Scope) -> tuple[str, dict]:
    """More than three missing readings in a row of a known metric. How often it is read is measured, not assumed."""
    start = max(scope.earlier, scope.read_at - timedelta(days=retention_days()))
    return f"""WITH p AS (SELECT r.service, r.name, r.series, r.connection_id, r.ts FROM telemetry_records r WHERE {RANGE} AND r.kind='metric' AND r.name = ANY(%(names)s) AND r.service = ANY(%(services)s)),
                          steps AS (SELECT service, name, extract(epoch FROM ts - lag(ts) OVER (PARTITION BY connection_id, series ORDER BY ts))::float8 AS s FROM p),
                          every AS (SELECT service, name, percentile_cont(0.5) WITHIN GROUP (ORDER BY s) AS s FROM steps WHERE s > 0 GROUP BY 1, 2),
                          times AS (SELECT service, name, ts FROM p UNION SELECT service, name, t FROM every, unnest(ARRAY[%(from)s, %(end)s]::timestamptz[]) t),
                          pairs AS (SELECT service, name, ts, lead(ts) OVER (PARTITION BY service, name ORDER BY ts) AS next FROM times)
                     SELECT service, name, ts, next, e.s::float8 AS every, floor(extract(epoch FROM next - ts) / e.s)::int - 1 AS missing
                     FROM pairs JOIN every e USING (service, name) WHERE extract(epoch FROM next - ts) > 4 * e.s + CASE WHEN next = %(end)s AND %(fresh)s THEN 30 ELSE 0 END
                     ORDER BY ts, service, name LIMIT 500""", {"from": start, "fresh": scope.preliminary}


def _gaps(rows: list[dict]) -> tuple[Gap, ...]:
    return tuple(Gap(r["service"], r["name"], r["ts"], r["next"], r["missing"], round(r["every"], 1)) for r in rows)


# ---------- requests ----------

SPAN_REQUESTS = (f"""SELECT r.service, {WINDOW} AS win, date_trunc('minute', r.ts, 'UTC') AS minute, count(*) FILTER (WHERE {FAILED}) AS bad, count(*) FILTER (WHERE {CODE} LIKE '4__') AS refused,
                            percentile_cont(ARRAY[0.5, 0.95]) WITHIN GROUP (ORDER BY r.duration_ms) AS p, {REF}
                     FROM telemetry_records r WHERE {RANGE} AND r.kind='span' AND r.attributes->>'span.kind' IN ('server', 'consumer') AND r.service = ANY(%(services)s) GROUP BY 1, 2, 3""", {})


def _span_requests(rows: list[dict]) -> list[Requests]:
    return [Requests(r["service"], r["win"], r["minute"], "span", r["n"], r["bad"], r["refused"], *(r["p"] or (None, None)), _ref(r)) for r in rows]


# The increase between two readings. A value that fell started again at zero, and so did a series that appears while its metric was already being read.
COUNTER_REQUESTS = (f"""WITH p AS (SELECT r.id, r.service, r.name, r.ts, r.value, {WINDOW} AS win, {LABEL_CODE} AS code, s.type, lag(r.value) OVER (PARTITION BY r.connection_id, r.series ORDER BY r.ts, r.id) AS before,
                                       min(r.ts) OVER (PARTITION BY r.connection_id, r.service, r.name) AS begin
                                FROM telemetry_records r JOIN telemetry_series s ON s.connection_id=r.connection_id AND s.series=r.series AND s.org_id=r.org_id
                                WHERE {RANGE} AND r.kind='metric' AND r.name = ANY(%(counters)s) AND s.type IN ('counter', 'delta') AND r.service = ANY(%(services)s)),
                          r AS (SELECT *, CASE WHEN type='delta' OR value < before THEN value WHEN before IS NOT NULL THEN value - before WHEN ts > begin THEN value END AS up FROM p)
                     SELECT r.service, r.name, r.win, date_trunc('minute', r.ts, 'UTC') AS minute, sum(r.up) AS total, coalesce(sum(r.up) FILTER (WHERE r.code LIKE '5__'), 0) AS bad, coalesce(sum(r.up) FILTER (WHERE r.code LIKE '4__'), 0) AS refused, {REF}
                     FROM r WHERE r.up IS NOT NULL GROUP BY 1, 2, 3, 4""", {"counters": [n for n, m in METRICS.items() if m == "requests"]})


def _counter_requests(rows: list[dict]) -> list[Requests]:
    best = {}
    for r in rows:
        best[r["service"]] = min(best.get(r["service"], r["name"]), r["name"], key=RANK.__getitem__)
    return [Requests(r["service"], r["win"], r["minute"], "counter", r["total"], r["bad"], r["refused"], None, None, _ref(r)) for r in rows if r["name"] == best[r["service"]]]


def _request_coverage(requests: list[Requests]) -> RequestCoverage:
    """Compared only for services that count their requests; the counter comes before the histogram."""
    n: dict = defaultdict(float)
    for r in requests:
        if r.window == "incident":
            n[r.service, r.source] += r.total
    stored = counted = 0.0
    for s in {s for s, src in n if src != "span"}:
        counted += n.get((s, "counter")) or n.get((s, "histogram"), 0)
        stored += n.get((s, "span"), 0)
    everything = int(sum(v for (_, src), v in n.items() if src == "span"))
    return RequestCoverage(everything, round(counted), min(1.0, stored / counted)) if counted else RequestCoverage(everything, None, None)


# ---------- metrics ----------

SERIES = (f"""SELECT r.connection_id, r.series, r.service, r.name, count(*) AS n FROM telemetry_records r WHERE {RANGE} AND r.kind='metric' AND r.service = ANY(%(services)s) GROUP BY 1, 2, 3, 4""", {})


def _wanted(found: list[dict]):
    unknown = tuple(sorted({r["name"] for r in found} - set(METRICS))[:200])
    wanted = [r for r in found if METRICS.get(r["name"]) not in (None, "requests")]
    first = {}
    for r in wanted:
        k = r["service"], METRICS[r["name"]]
        first[k] = min(first.get(k, r["name"]), r["name"], key=RANK.__getitem__)
    wanted = sorted((r for r in wanted if first[r["service"], METRICS[r["name"]]] == r["name"]), key=lambda r: (RANK[r["name"]], r["service"], str(r["connection_id"]), r["series"]))
    take, total = [], 0
    for r in wanted:  # whole series only: half a series would look like a gap
        if len(take) == MAX_SERIES or total + r["n"] > MAX_POINTS:
            break
        take.append(r)
        total += r["n"]
    cut = [Shortened("metric points", total, sum(r["n"] for r in wanted))] if len(take) < len(wanted) else []
    return take, unknown, cut


POINTS = f"""SELECT r.connection_id, r.series, r.id, r.service, r.name, r.ts, r.value, r.detail, r.attributes, {WINDOW} AS win, {OWN_TIME} AS own, s.type, s.unit
             FROM telemetry_records r JOIN unnest(%(c)s::uuid[], %(s)s::text[]) w(c, s) ON w.c=r.connection_id AND w.s=r.series JOIN telemetry_series s ON s.connection_id=r.connection_id AND s.series=r.series AND s.org_id=r.org_id
             WHERE {RANGE} AND r.kind='metric' ORDER BY r.connection_id, r.series, r.ts, r.id"""


def _metrics(rows: list[dict]):
    groups: dict = defaultdict(list)
    for r in rows:
        groups[r["connection_id"], r["series"]].append(r)
    readings, steps = [], []
    for g in groups.values():
        measure = METRICS[g[0]["name"]]
        if measure == "latency":
            steps += _histogram_steps(g)
            continue
        labels = tuple(sorted((str(k), str(v)) for k, v in g[0]["attributes"].items()))
        for prev, r in zip([None, *g], g):
            value, ids = r["value"], (r["id"],)
            if r["type"] == "counter":  # seconds of work become cores
                gap = (r["ts"] - prev["ts"]).total_seconds() if prev else 0
                if gap <= 0:
                    continue
                value, ids = (r["value"] - prev["value"] if r["value"] >= prev["value"] else r["value"]) / gap, (prev["id"], r["id"])
            elif measure == "cpu" and r["type"] == "delta":
                continue  # an amount without a known length of time cannot become cores
            readings.append(Reading(r["service"], measure, r["name"], labels, r["win"], r["ts"], value, ids, r["own"] and (prev is None or len(ids) == 1 or prev["own"])))
    return tuple(sorted(readings, key=lambda r: (r.at, r.service, r.measure, r.labels))), _histogram_requests(steps), _histogram_latency(steps)


def _histogram_steps(g: list[dict]) -> list[dict]:
    """What was added between two readings of a histogram."""
    out, prev = [], None
    for r in g:
        d = r["detail"] or {}
        if r["type"] == "histogram_delta":
            step = d
        elif r["type"] != "histogram":
            return []
        else:
            p, prev = prev, d
            if p is None:
                continue
            fresh = d["count"] < p["count"] or d.get("bounds") != p.get("bounds")
            step = d if fresh else {"count": d["count"] - p["count"], "bounds": d.get("bounds"), "buckets": [a - b for a, b in zip(d.get("buckets") or [], p.get("buckets") or [])]}
        if step["count"] > 0:
            code = next((str(r["attributes"][k]) for k in ("http.response.status_code", "http.status_code", "status_code", "code") if k in r["attributes"]), "")
            scale = 1 if r["unit"] == "ms" or r["name"] == "http.server.duration" and r["unit"] != "s" else 1000
            out.append({"service": r["service"], "win": r["win"], "minute": r["ts"].replace(second=0, microsecond=0), "code": code, "n": step["count"], "bounds": tuple(b * scale for b in step.get("bounds") or ()), "buckets": step.get("buckets") or [], "id": r["id"]})
    return out


def _histogram_requests(steps: list[dict]) -> list[Requests]:
    groups: dict = defaultdict(list)
    for s in steps:
        groups[s["service"], s["win"], s["minute"]].append(s)
    out = []
    for (service, win, minute), g in groups.items():
        bounds, added = _merged(g)
        ids = sorted(s["id"] for s in g)
        part = lambda c: sum(s["n"] for s in g if len(s["code"]) == 3 and s["code"][0] == c)
        out.append(Requests(service, win, minute, "histogram", sum(s["n"] for s in g), part("5"), part("4"), quantile(0.5, bounds, added), quantile(0.95, bounds, added),
                            Ref(len(ids), tuple(ids[:EXAMPLES]), hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest())))
    return out


def _merged(g: list[dict]) -> tuple[list[float], list[float]]:
    """Histograms with the same limits added up; the most used limits when there are several."""
    bounds = max({s["bounds"] for s in g}, key=lambda b: (sum(s["n"] for s in g if s["bounds"] == b), b))
    return list(bounds), [sum(c) for c in zip(*[s["buckets"] for s in g if s["bounds"] == bounds and s["buckets"]])]


def _histogram_latency(steps: list[dict]) -> tuple[Latency, ...]:
    groups: dict = defaultdict(list)
    for s in steps:
        groups[s["service"], s["win"]].append(s)
    return tuple(Latency(service, win, sum(s["n"] for s in g), quantile(0.95, *_merged(g))) for (service, win), g in sorted(groups.items()))


# ---------- traces ----------

STEPS = f"""SELECT r.id, r.trace_id, r.span_id, r.parent_span_id, r.service, r.name, coalesce(r.attributes->>'span.kind', '') AS kind, {WINDOW} AS win, r.ts, r.duration_ms AS dur, coalesce({FAILED}, false) AS failed,
                   coalesce(r.attributes->>'db.system.name', r.attributes->>'db.system') AS db, {PEER} AS peer, {OWN_TIME} AS own_time,
                   CASE WHEN r.status='error' THEN concat_ws(' ', r.attributes->>'exception.type', r.attributes->>'exception.message', r.attributes->>'status.message', r.attributes->>'error.type') END AS problem
            FROM telemetry_records r WHERE {RANGE} AND r.kind='span'"""


def _facts(r: dict) -> TraceFacts:
    patterns = r["patterns"] or []
    if len(patterns) > facts.MAX_PATTERNS:  # nothing may be calculated from a part of the requests
        raise RunError(409, "too_much_data", "The failed and slow requests of this window are too different from each other to be compared. Please choose a shorter time window.")
    at = lambda t: datetime.fromisoformat(t) if t else None
    return TraceFacts(
        tuple(Steps(o, w, "callers" if c else "own", n, bad, slow, gone, p95, tuple(ids), sha) for o, w, c, n, bad, slow, gone, p95, ids, sha in r["steps"] or []),
        tuple(TracePattern(n, bad, slow, tuple(o), tuple(b), tuple(all_), tuple(Share(*x) for x in shares), tuple(ex), at(first), at(last), sha) for n, bad, slow, o, b, all_, shares, ex, first, last, sha in patterns),
        tuple(Chain(tuple(path), n, tuple(ex), sha) for path, n, ex, sha in r["chains"] or []), tuple(Call(*x[:7], tuple(x[7]), x[8]) for x in r["calls"] or []),
        tuple(Began(o, what, at(t), i) for o, what, t, i in r["began"] or []),
        tuple(Ended(o, what, at(t), i, after, good, at(next_), next_id, at(seen)) for o, what, t, i, after, good, next_, next_id, seen in r["ended"] or []))

CHOSEN = f"""WITH s AS MATERIALIZED (SELECT r.trace_id, r.span_id, r.parent_span_id, r.ts, r.duration_ms, {FAILED} AS bad FROM telemetry_records r WHERE {RANGE} AND r.kind='span'),
                        t AS (SELECT s.trace_id, min(s.ts) AS ts, extract(epoch FROM max(s.ts + coalesce(s.duration_ms, 0) * interval '1 millisecond') - min(s.ts))::float8 * 1000 AS ms, count(*) AS n, bool_or(s.bad) AS bad,
                                     bool_or(s.parent_span_id IS NOT NULL AND p.span_id IS NULL) AS broken
                              FROM s LEFT JOIN (SELECT DISTINCT trace_id, span_id FROM s) p ON p.trace_id=s.trace_id AND p.span_id=s.parent_span_id GROUP BY s.trace_id),
                        w AS MATERIALIZED (SELECT r.*, {WINDOW} AS win FROM t r),
                        a AS (SELECT *, CASE WHEN bad THEN 'failed' WHEN row_number() OVER (PARTITION BY bad ORDER BY ms DESC, trace_id) <= %(slow)s THEN 'slow' ELSE 'normal' END AS grp FROM w WHERE win='incident'),
                        b AS (SELECT *, row_number() OVER (PARTITION BY grp ORDER BY CASE grp WHEN 'failed' THEN extract(epoch FROM ts) WHEN 'slow' THEN -ms ELSE 0 END, trace_id) AS place FROM a)
                   SELECT (SELECT json_agg(x) FROM (SELECT win, count(*) AS total, count(*) FILTER (WHERE bad) AS failed, count(*) FILTER (WHERE broken) AS incomplete FROM w GROUP BY win) x) AS counts,
                          (SELECT json_agg(x ORDER BY x.grp, x.place) FROM (SELECT trace_id, ts, ms, n, grp, place FROM b WHERE (grp='failed' AND place <= %(failed)s) OR grp='slow' OR (grp='normal' AND place <= %(normal)s)) x) AS chosen"""


def _chosen(r: dict):
    counts = tuple(TraceCount(c["win"], c["total"], c["failed"], c["incomplete"]) for c in sorted(r["counts"] or [], key=lambda c: ("earlier", "lead", "incident").index(c["win"])))
    chosen = r["chosen"] or []
    open_, spans = [], 0
    for c in chosen:
        if spans + min(c["n"], MAX_SPANS) > MAX_OPENED_SPANS:
            break
        open_.append(c)
        spans += min(c["n"], MAX_SPANS)
    cut = [Shortened("opened traces", len(open_), len(chosen))] if len(open_) < len(chosen) else []
    if n := sum(c["n"] > MAX_SPANS for c in open_):
        cut.append(Shortened("traces opened completely", len(open_) - n, len(open_)))
    return counts, open_, cut


OPENED_SPANS = f"""SELECT * FROM (SELECT r.id, r.trace_id, r.span_id, r.parent_span_id, r.service, r.name, r.attributes->>'span.kind' AS kind, {FAILED} AS bad, r.ts, r.duration_ms, {CODE} AS code, {OWN_TIME} AS own,
                                       coalesce(r.attributes->>'db.system.name', r.attributes->>'db.system') AS db, {PEER} AS peer,
                                       row_number() OVER (PARTITION BY r.trace_id ORDER BY r.ts, r.id) AS place
                                FROM telemetry_records r WHERE {RANGE} AND r.kind='span' AND r.trace_id = ANY(%(ids)s)) x WHERE place <= {MAX_SPANS} ORDER BY trace_id, place"""


def _open(chosen: list[dict], rows: list[dict]) -> tuple[Trace, ...]:
    groups: dict = defaultdict(list)
    for s in rows:
        groups[s["trace_id"]].append(s)
    return tuple(Trace(c["trace_id"], c["grp"], datetime.fromisoformat(c["ts"]), c["ms"], c["n"], _spans(groups[c["trace_id"]], c["n"] > MAX_SPANS)) for c in chosen)


def _spans(rows: list[dict], partial: bool) -> tuple[Span, ...]:
    """Own time: the time of a step minus the time covered by the steps below it. Steps that run side by side count once."""
    ids, below = {r["span_id"] for r in rows}, defaultdict(list)
    for r in rows:
        if r["parent_span_id"] and r["duration_ms"] is not None:
            a = r["ts"].timestamp() * 1000
            below[r["parent_span_id"]].append((a, a + r["duration_ms"]))
    out = []
    for r in rows:
        own = None
        if r["duration_ms"] is not None and not partial:
            begin = at = r["ts"].timestamp() * 1000
            end, covered = begin + r["duration_ms"], 0.0
            for a, b in sorted(below[r["span_id"]]):
                a, b = max(a, at), min(b, end)
                if b > a:
                    covered, at = covered + b - a, b
            own = round(max(0.0, r["duration_ms"] - covered), 3)
        out.append(Span(r["id"], r["span_id"], r["parent_span_id"], r["service"], hide(r["name"])[:TEXT], r["kind"] or "", r["bad"], r["ts"], r["duration_ms"], own, r["code"],
                        (f"db:{r['db']}" if r["db"] else r["peer"]) if r["kind"] in ("client", "producer") else None, bool(r["parent_span_id"]) and r["parent_span_id"] not in ids and not partial, r["own"]))
    return tuple(out)


# ---------- logs ----------

ERRORS = f"{RANGE} AND r.kind='log' AND r.severity IN ('ERROR', 'CRITICAL')"
PATTERNS = (f"""SELECT x.*, count(*) OVER () AS patterns FROM (SELECT r.service, {WINDOW} AS win, {PATTERN} AS pattern, min(r.ts) AS first, max(r.ts) AS last, left((array_agg(r.body ORDER BY r.id))[1], {TEXT}) AS example,
                       count(*) FILTER (WHERE r.severity='CRITICAL') AS critical, min(r.ts) FILTER (WHERE {OWN_TIME}) AS began, {REF}
                FROM telemetry_records r WHERE {ERRORS} GROUP BY 1, 2, 3) x ORDER BY n DESC, service, win, pattern LIMIT {MAX_PATTERNS}""", {})
LINES = f"""SELECT * FROM (SELECT r.id, r.service, r.ts, r.severity, left(r.body, {TEXT}) AS body, r.trace_id, {OWN_TIME} AS own, count(*) OVER () AS n,
                                    row_number() OVER (ORDER BY r.ts, r.id) AS oldest, row_number() OVER (ORDER BY r.ts DESC, r.id DESC) AS newest
                             FROM telemetry_records r WHERE {ERRORS} AND r.ts >= %(lead)s) x WHERE oldest <= %(half)s OR newest <= %(half)s ORDER BY ts, id"""


def _logs(rows: list[dict], lines: list[dict]):
    cut = [Shortened("log patterns", len(rows), rows[0]["patterns"])] if rows and rows[0]["patterns"] > len(rows) else []
    patterns = tuple(LogPattern(r["service"], r["win"], hide(r["pattern"]), r["n"], r["first"], r["last"], hide(r["example"]), _ref(r), r["critical"], r["began"]) for r in rows)
    if lines and lines[0]["n"] > len(lines):
        cut.append(Shortened("error log lines", len(lines), lines[0]["n"]))
    return patterns, tuple(LogLine(r["id"], r["service"], r["ts"], r["severity"], hide(r["body"]), r["trace_id"], r["own"]) for r in lines), cut


# ---------- the originals behind the statements ----------

# ---------- releases ----------

RELEASES = (f"""SELECT r.id, r.service, r.ts, {WINDOW} AS win, r.attributes AS a FROM telemetry_records r
                WHERE {RANGE} AND r.kind='log' AND r.attributes->>'event.name'='deployment' ORDER BY r.ts DESC, r.id DESC LIMIT {MAX_RELEASES}""", {})
_COMMIT = re.compile(r"[0-9a-f]{40}")


def _releases(rows: list[dict]) -> tuple[Release, ...]:
    """The pipeline sends them as log records with the names of the OpenTelemetry conventions (lab/pipeline.py)."""
    def text(a: dict, name: str, most: int, lines: bool = False) -> str:
        v = hide(str(a.get(name) or ""))[:most]
        return v if lines else " ".join(v.split())

    def commit(a: dict, name: str) -> str | None:
        v = str(a.get(name) or "")
        return v if _COMMIT.fullmatch(v) else None

    return tuple(Release(r["id"], r["service"], r["win"], r["ts"], text(a, "service.version", 40), text(a, "service.version.previous", 40), commit(a, "vcs.ref.head.revision"), commit(a, "vcs.ref.base.revision"),
                         text(a, "vcs.change.title", 200), text(a, "vcs.change.files", 500), text(a, "vcs.change.diff", DIFF, lines=True), text(a, "deployment.reason", 80).startswith("takes back"))
                 for r in reversed(rows) for a in [r["a"] or {}])


def originals(conn, scope: Scope, ids: list[int], traces: list[str]) -> tuple[dict[int, dict], dict[str, dict]]:
    """The cited records and traces, with a checksum of what was received. Asked when saving, so only for what is really cited. Records never change;
    one that was deleted in between because of its age is missing in the answer."""
    args = {"org": scope.org_id, "env": scope.environment, "cls": scope.data_class, "earlier": scope.earlier, "end": scope.end, "ids": ids, "traces": traces}
    a = conn.execute(f"""SELECT r.id, r.connection_id, r.kind, r.service, r.ts, r.received_at, r.trace_id, r.span_id, r.parent_span_id, r.name, r.value, r.duration_ms, r.severity, r.status, left(r.body, {TEXT + 1}) AS body, {CODE} AS code, r.issues,
                                encode(sha256(convert_to(r.raw::text, 'UTF8')), 'hex') AS sha FROM telemetry_records r WHERE {RANGE} AND r.id = ANY(%(ids)s::bigint[])""", args)
    b = conn.execute(f"""SELECT r.trace_id, min(r.ts) AS ts, array_agg(DISTINCT r.service ORDER BY r.service) AS services, count(*) FILTER (WHERE {FAILED}) AS failed, {REF}
                         FROM telemetry_records r WHERE {RANGE} AND r.kind='span' AND r.trace_id = ANY(%(traces)s::text[]) GROUP BY 1""", args)
    return {r["id"]: r | {"name": hide(r["name"])[:TEXT], "body": hide(r["body"])} for r in a.fetchall()}, {r["trace_id"]: r for r in b.fetchall()}


# ---------- after the run ----------

def late(conn, org_id: str, seen: dict) -> int | None:
    """Records of the same windows that arrived after the run. None when they are no longer stored. `seen` is the scope of a saved snapshot."""
    r = conn.execute(
        """SELECT count(*) AS n, now() - %(read)s::timestamptz > make_interval(days => %(days)s) AS gone FROM telemetry_records r
           WHERE r.org_id=%(org)s AND r.environment=%(env)s AND r.data_class=%(cls)s AND r.ts >= %(earlier)s AND r.ts < %(end)s AND r.received_at > %(read)s::timestamptz - interval '2 minutes'""",
        {"org": org_id, "env": seen["environment"], "cls": seen["source"], "earlier": seen["windows"]["earlier"]["start"], "end": seen["windows"]["incident"]["end"], "read": seen["readAt"], "days": retention_days()}).fetchone()
    return None if r["gone"] else max(0, r["n"] - seen["recentRecords"])
