"""Automatic detection: AEGIS looks at the telemetry that a company sends, once a minute, and opens an incident by itself.

- It uses the rules of the investigation (intelligence/anomalies.py) without changing them, and is stricter: more failures are needed, the same sign
  must be there in two looks in a row, and trouble that was there before does not count. Every service is judged by the same rules; no name is special.
- Signs that come on top of those rules: many users are suddenly refused at sign-in, and a database or a service that its callers cannot connect to.
  They are the detection's own; the investigation and its scores do not use them.
- One environment has at most one open incident. A service that joins later is added to it; a separate second cause is told again.
- "Normal" is the half hour before. While an incident is open, normal stays the time before it, so that a long fault does not become normal.
- Which environments send data is remembered from the intake, so that a database without data is not asked and can sleep.
- It never repairs anything. The cause it names is a suspicion from fixed rules, without an AI model; the AI agent (ai_agent.py) looks at the incident afterwards."""
from __future__ import annotations

import asyncio
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import psycopg
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from . import ai_agent, alerts, changes, db, repo, urgent, webhook
from .core import redact
from .intelligence import anomalies, dependencies, retrieval, run as runs, scoring
from .intelligence.errors import RunError
from .intelligence.scope import LEAD, Scope

log = logging.getLogger("aegis.detection")
ACTOR = "AEGIS automatic detection"
EVERY_S, SOON_S, FIRST_S, LOOK_S, MAX_STREAMS = 60, 20, 20, 20, 50  # SOON: the second look after a first sign
NOW, NORMAL = timedelta(minutes=5), timedelta(minutes=30)
CONFIRM, CALM = 2, 2                # looks in a row
SECOND_LOOK = timedelta(minutes=5)  # after opening, when the cause was not clear yet
SAME_INCIDENT = timedelta(minutes=30)
SAME_ALERT = timedelta(minutes=15)  # an alert this long before is about the same trouble
GIVE_UP = timedelta(hours=5)        # an investigation covers at most 6 hours
SILENT, FORGET = timedelta(minutes=3), timedelta(hours=1)
REGULAR = 29                        # of 30 minutes with data: only then is silence strange
# Stricter than the investigation, which may report every small sign because a person already asked.
FAILS, FAIL_SHARE, FAIL_SHARE_NEW = 5, 0.05, 0.20  # NEW: there is no normal time to compare with
SLOW, SLOW_SHARE, SLOW_REQUESTS, SLOW_REQUESTS_BLIND = 5, 0.10, 20, 100  # BLIND: only a histogram, so the number of slow requests is not known
LINES = 10
MORE_MS = 3000  # one lookup for the explanation may take this long
REFUSED, REFUSED_SHARE, REFUSED_TIMES, REFUSED_NORMAL = 10, 0.10, 5, 100  # sign-ins refused: number, share, times the usual share, requests needed to know what is usual

SAYS = {"errors": "requests fail", "latency": "answers are slow", "health": "is not reachable", "silent": "stopped sending data", "crash": "crashed", "memory": "memory is nearly full", "cpu": "uses much more CPU than usual",
        "logs": "writes many new errors", "database": "database trouble", "signin": "many users cannot sign in", "gone": "does not answer"}
ORDER = ("health", "gone", "crash", "errors", "database", "signin", "silent", "memory", "latency", "logs", "cpu")
RANK = {"critical": 0, "high": 1, "medium": 2}


@dataclass(frozen=True)
class Sign:
    service: str
    kind: str
    text: str
    severity: str
    began: datetime | None
    by: str = ""  # the caller whose errors name this service; empty: measured at the service itself

    @property
    def key(self) -> str:
        return f"{self.service}|{self.kind}"


@dataclass
class Stream:
    """One environment of one company, as far as this server knows it."""
    org: str
    environment: str
    source: str
    seen: datetime                   # last request from its sender, also a refused one
    refused: datetime | None = None  # last time that data was not stored: then silence proves nothing
    loaded: bool = False
    watch: bool = True
    incident: str | None = None      # open incident
    started: datetime | None = None
    opened: datetime | None = None
    signs: set[str] = field(default_factory=set)
    hits: dict[str, int] = field(default_factory=dict)
    told: set[str] = field(default_factory=set)
    calm: int = 0
    unclear: bool = False
    named: bool = False  # the message named the cause from its callers' errors, which the investigation may not see
    slow: set[str] = field(default_factory=set)  # causes of the last investigation that are slow, not broken
    errors: list[dict] = field(default_factory=list)  # error texts of the last look
    looked: datetime | None = None
    said: str = "waiting"


_streams: dict[tuple[str, str, str], Stream] = {}
_lock = threading.Lock()
_since: datetime | None = None  # when this server began to watch


def _now() -> datetime:
    return datetime.now(timezone.utc)


def arrived(connection: dict, stored: bool) -> None:
    """Called by the intake for every request with a valid key."""
    k = str(connection["org_id"]), connection["environment"], connection["data_class"]
    if k[2] == "historical":
        return
    with _lock:
        s = _streams.get(k)
        if not s:
            if len(_streams) >= MAX_STREAMS:
                return
            s = _streams[k] = Stream(*k, _now())
        s.seen = _now()
        if not stored:
            s.refused = s.seen


def known(org: str, environment: str, source: str) -> Stream | None:
    return _streams.get((org, environment, source))


def drop(org: str) -> None:
    """The company was closed: stop watching it."""
    with _lock:
        for k in [k for k in _streams if k[0] == org]:
            del _streams[k]


def forget() -> None:
    global _since
    with _lock:
        _streams.clear()
        _since = None


# ---------- looking ----------

def _scope(s: Stream, at: datetime) -> Scope:
    start = at - NOW
    lead = min(s.started, start) - LEAD if s.incident and s.started else start - LEAD
    return Scope(s.org, s.environment, s.source, at, lead - NORMAL, lead, start, at, True)


def _failed(e, service: str) -> tuple[float, float]:
    """Failed requests and all, from the view that shows the largest share: the service itself, its callers, or its counters."""
    views = [(x.failed, x.total) for x in e.facts.steps if x.owner == service and x.window == "incident"]
    mine = [r for r in e.requests if r.service == service and r.window == "incident" and r.source == "counter"]
    views.append((sum(r.server_errors for r in mine), sum(r.total for r in mine)))
    return max((v for v in views if v[1] >= 10), key=lambda v: v[0] / v[1], default=(0, 0))


def _loud(e, x: anomalies.Signal) -> str | None:
    """The severity of a sign that is strong enough to wake people, or None."""
    if x.already:
        return None
    bad, total = _failed(e, x.service)
    share = bad / total if total else 0
    if x.kind == "errors" or x.kind == "database" and x.fault:
        return None if bad < FAILS or share < (FAIL_SHARE if x.compared else FAIL_SHARE_NEW) else "critical" if share >= 0.5 else "high"
    if x.kind == "latency":
        steps = [s for s in e.facts.steps if s.owner == x.service and s.window == "incident" and s.total]
        if steps:
            return "high" if any(s.total >= SLOW_REQUESTS and s.slow >= SLOW and s.slow / s.total >= SLOW_SHARE for s in steps) else None
        return "high" if x.records >= SLOW_REQUESTS_BLIND else None
    if x.kind == "logs":
        return "high" if x.records >= LINES else None
    if x.kind == "health":
        return "critical"
    return "medium" if x.kind == "cpu" else "high"  # a busy processor alone harms nobody: an incident, but no alarm


def _silent(s: Stream, at: datetime) -> list[Sign]:
    """Services that sent something in every minute and now send nothing. The arrival time counts: a sender's clock can be wrong."""
    if s.refused and at - s.refused < NORMAL or _since and at - _since < SILENT + NOW:  # nobody could send while this server was off
        return []
    with db.read() as conn:
        rows = conn.execute("""SELECT service, count(DISTINCT date_bin('1 minute', received_at, %(from)s)) AS minutes, max(last) AS last
                               FROM (SELECT service, received_at, max(received_at) OVER (PARTITION BY service) AS last FROM telemetry_records
                                     WHERE org_id=%(org)s AND environment=%(env)s AND data_class=%(cls)s AND received_at >= %(from)s AND received_at < %(at)s) r
                               WHERE received_at < %(quiet)s GROUP BY 1""", {"org": s.org, "env": s.environment, "cls": s.source, "from": at - NORMAL - SILENT, "quiet": at - SILENT, "at": at}).fetchall()
    quiet = [r for r in rows if r["minutes"] >= REGULAR and at - r["last"] >= SILENT]
    if not quiet:
        return []
    everything = len(quiet) == len(rows)
    return [Sign(r["service"], "silent", f"No data since {r['last']:%H:%M} UTC, after data in every minute" + (". Nothing arrives from this environment at all: the platform or its sender has stopped" if everything else ""), "critical" if everything else "high", r["last"]) for r in quiet]


_REFUSED = f"""SELECT r.service, count(*) FILTER (WHERE r.ts >= %(start)s) AS now, count(*) FILTER (WHERE r.ts >= %(start)s AND {retrieval.CODE} IN ('401', '403')) AS bad,
                      count(*) FILTER (WHERE r.ts < %(lead)s) AS before, count(*) FILTER (WHERE r.ts < %(lead)s AND {retrieval.CODE} IN ('401', '403')) AS usual,
                      min(r.ts) FILTER (WHERE r.ts >= %(start)s AND {retrieval.CODE} IN ('401', '403')) AS began
               FROM telemetry_records r WHERE {retrieval.RANGE} AND r.kind='span' AND r.attributes->>'span.kind'='server' GROUP BY 1"""


def _refused(conn, args: dict) -> list[Sign]:
    """Many more people than usual are refused at sign-in. A few wrong passwords are normal, so the usual share counts."""
    out = []
    for r in conn.execute(_REFUSED, args).fetchall():
        if r["bad"] >= REFUSED and r["before"] >= REFUSED_NORMAL and r["bad"] >= REFUSED_SHARE * r["now"] and r["bad"] * r["before"] >= REFUSED_TIMES * r["usual"] * r["now"]:
            out.append(Sign(r["service"], "signin", f"{r['bad']} of {r['now']} requests were refused because the sign-in was not accepted (before: {100 * r['usual'] / r['before']:.0f}%)", "critical" if r["bad"] >= 0.5 * r["now"] else "high", r["began"]))
    return out


_ERRORS = f"""SELECT service, db, type, own, count(*) AS n, (array_agg(text ORDER BY ts DESC))[1] AS text FROM (
    SELECT r.service, coalesce(r.attributes->>'db.system.name', r.attributes->>'db.system') AS db, r.ts, coalesce(r.attributes->>'exception.type', r.attributes->>'error.type', '') AS type, true AS own,
           CASE WHEN r.attributes ? 'exception.message' THEN concat_ws(': ', r.attributes->>'exception.type', r.attributes->>'exception.message') ELSE coalesce(r.attributes->>'status.message', r.attributes->>'exception.type') END AS text
    FROM telemetry_records r WHERE {retrieval.RANGE} AND r.kind='span' AND {retrieval.FAILED}
    UNION ALL
    SELECT r.service, NULL, r.ts, coalesce(r.attributes->>'exception.type', {retrieval.PATTERN}), r.attributes ? 'exception.type',
           CASE WHEN r.attributes ? 'exception.type' THEN concat_ws(': ', r.attributes->>'exception.type', r.attributes->>'exception.message') ELSE r.body END
    FROM telemetry_records r WHERE {retrieval.RANGE} AND r.kind='log' AND r.severity IN ('ERROR', 'CRITICAL')) x
    WHERE length(text) > 3 GROUP BY 1, 2, 3, 4 ORDER BY own DESC, n DESC LIMIT 50"""
PORT = "coalesce(r.attributes->>'server.port', r.attributes->>'net.peer.port', substring(coalesce(r.attributes->>'url.full', r.attributes->>'http.url') FROM '^[a-z]+://[^/?#]*:([0-9]{1,5})'))"
_USED = f"""SELECT DISTINCT r.service, coalesce(r.attributes->>'db.system.name', r.attributes->>'db.system') AS db, {PORT} AS port
            FROM telemetry_records r WHERE {retrieval.RANGE} AND r.kind='span' AND coalesce(r.attributes->>'db.system.name', r.attributes->>'db.system') IS NOT NULL LIMIT 200"""
_CALL = f"r.kind='span' AND r.attributes->>'span.kind'='client' AND coalesce(r.attributes->>'db.system.name', r.attributes->>'db.system') IS NULL"
_LOST = f"""SELECT r.service AS caller, {retrieval.PEER} AS host, {PORT} AS port, count(*) AS n, min(r.ts) AS began FROM telemetry_records r
            WHERE {retrieval.RANGE} AND r.ts >= %(start)s AND {_CALL} AND {retrieval.FAILED}
              AND concat_ws(' ', r.attributes->>'exception.type', r.attributes->>'exception.message', r.attributes->>'status.message', r.attributes->>'error.type') ~* %(gone)s
            GROUP BY 1, 2, 3 HAVING count(*) >= {FAILS} AND {retrieval.PEER} IS NOT NULL AND {PORT} IS NOT NULL ORDER BY n DESC LIMIT 5"""
_ANSWERED = f"""SELECT DISTINCT k.service FROM (SELECT r.trace_id, r.span_id, r.service FROM telemetry_records r WHERE {retrieval.RANGE} AND {_CALL} AND r.service=%(caller)s
                  AND {retrieval.PEER}=%(host)s AND {PORT}=%(port)s AND r.ts < %(began)s ORDER BY r.ts DESC LIMIT 50) c
                CROSS JOIN LATERAL (SELECT k.service FROM telemetry_records k WHERE k.org_id=%(org)s AND k.trace_id=c.trace_id AND k.parent_span_id=c.span_id AND k.kind='span'
                  AND k.service<>c.service AND k.environment=%(env)s AND k.data_class=%(cls)s LIMIT 1) k"""


def _reached(conn, args: dict) -> list[dict]:
    """Addresses that a caller cannot connect to any more, with the service that answered this caller there in its last 50 calls, if it was always the same one."""
    out = []
    for r in conn.execute(_LOST, args | {"gone": urgent.GONE}).fetchall():
        who = conn.execute(_ANSWERED, args | {k: r[k] for k in ("caller", "host", "port", "began")}).fetchall()
        if len(who) == 1:
            out.append(r | {"target": who[0]["service"]})
    return out


def _blocked(errors: list[dict], used: list[dict], signs: list[Sign]) -> list[Sign]:
    """A database that a service cannot connect to any more. Some libraries give up before they write a step for the database, so only the error text names it."""
    out = {}
    for e in errors:
        began = next((x.began for x in signs if x.service == e["service"] and x.kind == "errors"), None)
        d = None if e["db"] or e["n"] < FAILS or began is None else urgent.database_of(e["text"], [u for u in used if u["service"] == e["service"]])
        if d and not any(x.service == f"db:{d}" for x in signs):
            out.setdefault(d, Sign(f"db:{d}", "database", f"{e['service']} cannot connect to it ({e['n']} errors)", "critical", began, e["service"]))
    return list(out.values())


def _gone(rows: list[dict], signs: list[Sign]) -> list[Sign]:
    """A service that its caller cannot connect to any more. The call names only an address, and the service that answered there before is the one."""
    failing, out = {x.service for x in signs if x.kind == "errors"}, {}
    for r in sorted(rows, key=lambda r: -r["n"]):
        if r["caller"] in failing or r["target"] in failing:
            out.setdefault(r["target"], Sign(r["target"], "gone", f"{r['caller']} cannot connect to it ({r['n']} calls)", "critical", r["began"], r["caller"]))
    return list(out.values())


def _more(conn, s: Stream, sc, found: list[Sign]) -> None:
    """Refused sign-ins, the error texts, and what they say about a service or database that sends nothing itself. Adds to `found`."""
    args = {"org": s.org, "env": s.environment, "cls": s.source, "earlier": sc.earlier, "lead": sc.lead, "start": sc.start, "end": sc.end}
    found += _refused(conn, args)
    if not found:
        return
    s.errors = conn.execute(_ERRORS, args | {"earlier": max(sc.start, min(x.began or sc.start for x in found) - timedelta(seconds=5))}).fetchall()
    if any(urgent.unreachable(x["text"]) for x in s.errors):
        found += _blocked(s.errors, conn.execute(_USED, args).fetchall(), found) + _gone(_reached(conn, args), found)


def look(s: Stream, at: datetime):
    """The strong signs of the last minutes, and what else was seen (to know when it is over)."""
    e = retrieval.read(s.org, _scope(s, at), retrieval.Control(LOOK_S))
    sig = anomalies.find(e)
    found = [Sign(x.service, x.kind, x.text, severity, x.began) for kinds in sig.abnormal.values() for x in kinds.values() if (severity := _loud(e, x))]
    found += _silent(s, at)
    s.errors = []
    try:
        with db.read() as conn, conn.transaction():
            conn.execute(f"SET LOCAL statement_timeout = {MORE_MS}")
            _more(conn, s, _scope(s, at), found)
    except psycopg.errors.QueryCanceled:  # the alarm does not wait for the explanation
        log.warning("the errors of a look could not be read in time")
    return found, e, sig


def _over(key: str, e, sig: anomalies.Signals, silent: set[str], at: datetime) -> bool:
    """Is this sign gone? No data is no proof of health."""
    service, kind = key.split("|")
    if service in silent:
        return False
    if kind in ("errors", "latency", "memory", "cpu", "health") or kind == "database" and anomalies.is_database(service):
        return (service, kind) in sig.normal
    return kind not in sig.of(service) and any(c.service == service and c.last and at - c.last < timedelta(minutes=2) for c in e.coverage)


def _causes(e, sig) -> list[str]:
    a = scoring.analyse(e, sig)
    return [c["service"] for p in a["problems"] for c in p["causes"]]


# ---------- acting ----------

def _load(s: Stream) -> None:
    with db.read() as conn:
        r = conn.execute("SELECT d.*, i.started_at FROM detections d LEFT JOIN incidents i ON i.id=d.incident_id WHERE d.org_id=%s AND d.environment=%s AND d.data_class=%s", (s.org, s.environment, s.source)).fetchone()
    s.incident = s.started = s.opened = None
    s.signs, s.told, s.watch = set(), set(), True
    if r:
        s.watch = r["watch"]
        if r["incident_id"] and not r["ended_at"]:
            s.incident, s.started, s.opened, s.signs = r["incident_id"], r["started_at"], r["opened_at"], set(r["signs"])
            s.told = {k.split("|")[0] for k in s.signs}
    s.loaded = True


def _name(service: str) -> str:
    return urgent.name(service)


def _title(signs: list[Sign], causes: list[str]) -> tuple[str, Sign]:
    """Names what was observed. The service that the rules suspect comes first, because its callers often look worse."""
    main = min(signs, key=lambda x: (causes.index(x.service) if x.service in causes else 99, RANK[x.severity], ORDER.index(x.kind), x.began or datetime.max.replace(tzinfo=timezone.utc)))
    others = len({x.service for x in signs} - {main.service})
    return redact(f"{_name(main.service)}: {SAYS[main.kind]}" + (f" ({others} more affected)" if others else ""))[:120], main


def _again(conn, s: Stream, signs: list[Sign], at: datetime) -> bool:
    """The trouble of a moment ago is back: the same incident goes on."""
    r = conn.execute("""UPDATE detections d SET ended_at=NULL FROM incidents i WHERE d.org_id=%s AND d.environment=%s AND d.data_class=%s AND i.id=d.incident_id
                        AND d.ended_at > %s AND i.started_at > %s AND d.signs && %s RETURNING d.incident_id, d.signs, d.opened_at, i.started_at""", (s.org, s.environment, s.source, at - SAME_INCIDENT, at - GIVE_UP, [x.key for x in signs])).fetchone()
    if not r:
        return False
    conn.execute("UPDATE incidents SET ended_at=NULL WHERE id=%s AND org_id=%s", (r["incident_id"], s.org))
    repo.add_audit(conn, s.org, r["incident_id"], "detection_again", "The trouble is back: " + "; ".join(f"{_name(x.service)}: {x.text}" for x in signs[:5]), actor=ACTOR)
    s.incident, s.started, s.opened, s.signs = r["incident_id"], r["started_at"], r["opened_at"], set(r["signs"]) | {x.key for x in signs}
    return True


def reported_by_alert(conn, org: str, scope: dict, iid: str) -> dict | None:
    """The open incident of this detection, for an alert about the same environment: one trouble is one incident. Locks the state until the end of the transaction."""
    k = org, scope["environment"], scope["source"]
    conn.execute("INSERT INTO detections (org_id,environment,data_class) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", k)
    return conn.execute("""SELECT i.id, i.title, i.provenance->>'severity' AS severity FROM (SELECT * FROM detections WHERE org_id=%s AND environment=%s AND data_class=%s FOR UPDATE) d
                           JOIN incidents i ON i.id=d.incident_id AND i.org_id=d.org_id WHERE d.ended_at IS NULL AND i.id<>%s""", (*k, iid)).fetchone()


def _adopt(conn, s: Stream, signs: list[Sign], seen: list[str], severity: str, at: datetime) -> dict | None:
    """An alert of the company's own tool has just opened an incident about the same environment. The detection goes on with it instead of opening a second one."""
    r = conn.execute("""SELECT id, title, started_at, provenance->>'severity' AS severity FROM incidents WHERE org_id=%s AND environment=%s AND data_class=%s AND source='submitted' AND ended_at IS NULL
                        AND provenance->>'origin'=%s AND created_at > %s AND started_at > %s ORDER BY created_at DESC LIMIT 1""", (s.org, s.environment, s.source, webhook.ORIGIN, at - SAME_ALERT, at - GIVE_UP)).fetchone()
    if not r:
        return None
    if RANK.get(r["severity"], 9) > RANK[severity]:
        conn.execute("UPDATE incidents SET provenance = provenance || %s WHERE id=%s AND org_id=%s", (Jsonb({"severity": severity}), r["id"], s.org))
    conn.execute("UPDATE detections SET incident_id=%s, signs=%s, opened_at=%s, ended_at=NULL WHERE org_id=%s AND environment=%s AND data_class=%s", (r["id"], sorted({x.key for x in signs}), at, s.org, s.environment, s.source))
    repo.add_audit(conn, s.org, r["id"], "detection_joined", f"The automatic detection sees the same trouble: {'; '.join(seen[:5])}", actor=ACTOR)
    s.incident, s.started, s.opened, s.signs = r["id"], r["started_at"], at, {x.key for x in signs}
    return r


def _decided(conn, s: Stream) -> bool:
    """A person decided about the cause or asked for an action. Both belong to one investigation, and a newer one would make them invalid."""
    return bool(conn.execute("""SELECT 1 WHERE EXISTS (SELECT 1 FROM decisions WHERE org_id=%s AND incident_id=%s) OR EXISTS (SELECT 1 FROM remediation_requests WHERE org_id=%s AND incident_id=%s)""", (s.org, s.incident) * 2).fetchone())


def _investigate(s: Stream) -> list[str]:
    """Lines for the message. An investigation that fails must not stop the alarm."""
    try:
        with db.read() as conn:
            if _decided(conn, s):
                s.unclear = False
                return []
        with db.read() as conn:
            inc = repo.get_incident(conn, s.org, s.incident)
        result = runs.Run(SimpleNamespace(org_id=s.org, email=ACTOR), inc).work()
    except RunError as e:
        s.unclear = True
        return [f"The cause was not looked for: {e.message}"]
    except Exception as e:  # noqa: BLE001
        log.warning("first investigation failed: %s", type(e).__name__)
        s.unclear = True
        return ["The cause was not looked for. Start an investigation in AEGIS."]
    s.unclear = not result["hypotheses"]
    s.slow = {h["service"] for h in result["hypotheses"] if h["failure"] == "slow"}
    if s.unclear:
        return ["The cause is not clear yet."]
    return [f"Suspected cause: {_name(h['service'])} ({h['failure']}), confidence {h['confidence']}. A person must confirm it." for h in result["hypotheses"][:2]]


def _released(releases, start: datetime) -> list[str]:
    """New versions that the company's pipeline reported (docs/RELEASE_STORY.md), the newest first."""
    near = [r for r in releases if not r.takes_back and timedelta(minutes=-2) < start - r.at < NORMAL]
    return [f"New version {r.version or 'without a number'} of {_name(r.service)} went live at {r.at:%H:%M} UTC" + (f": \"{r.title[:100]}\"" if r.title else "") + ". A hint, not a proof." for r in reversed(near)][:2]


def _changed(s: Stream) -> list[str]:
    try:
        with db.read() as conn:
            found = changes.near(conn, s.org, s.incident)
    except Exception as e:  # noqa: BLE001
        log.warning("changes could not be read: %s", type(e).__name__)
        return []
    return [changes.line(c) for c in found if not c["after"]][:2]


def _message(s: Stream, main: Sign, signs: list[Sign], seen: list[str], found: list[str], callers: set[str]) -> tuple[str | None, list[str]]:
    """The first line and the text for one of the five urgent faults, or nothing and a plain text for the others."""
    if main.by:  # the rules may see only the service in front of it
        found = [x for x in found if not x.startswith("Suspected cause")] + [f"This comes from the errors of {main.by}. A person must confirm it."]
    slow = main.kind == "latency" or main.service in s.slow
    reason = urgent.why(main.service, "latency" if slow else main.kind, s.errors, callers)
    g, gone = urgent.group(main.service, main.kind), any(urgent.unreachable(e["text"]) for e in s.errors if e["service"] in callers or main.service == f"db:{e['db']}")
    head = urgent.head(main.service, main.kind, gone and not any(e["service"] == main.service for e in s.errors), slow)
    affected = [_name(x) for x in dict.fromkeys(x.service for x in signs) if x != main.service]
    first = "slow database" if slow and g == "database" else "slow" if slow else "backend" if g == "errors" and head and head.endswith("does not answer") else g or ""
    return head, urgent.lines(seen, reason, found, urgent.CHECK.get(first), affected)


def _open(s: Stream, signs: list[Sign], causes: list[str], at: datetime, releases=(), calls=()) -> None:
    title, main = _title(signs, [x.service for x in signs if x.by] + causes)
    severity = min((x.severity for x in signs), key=RANK.__getitem__)
    start = min((x.began for x in signs if x.began), default=at - NOW)
    start = max(at - NOW - LEAD, min(start, at - timedelta(seconds=90)))
    scope = {"startedAt": start, "endedAt": None, "environment": s.environment, "source": s.source}
    seen = [f"{_name(x.service)}: {x.text}" for x in sorted(signs, key=lambda x: (x is not main, RANK[x.severity], ORDER.index(x.kind)))]
    inc = {"id": f"auto-{uuid.uuid4().hex[:16]}", "title": title, "window": f"{start:%Y-%m-%d %H:%M} to now UTC", "alerts": [redact(x)[:200] for x in seen[:10]], "telemetry": [], "note": "Opened by the automatic detection of AEGIS; no ground truth."}
    with db.connect() as conn:
        conn.execute("INSERT INTO detections (org_id,environment,data_class) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (s.org, s.environment, s.source))
        row = conn.execute("SELECT * FROM detections WHERE org_id=%s AND environment=%s AND data_class=%s FOR UPDATE", (s.org, s.environment, s.source)).fetchone()
        if not row["watch"] or row["incident_id"] and not row["ended_at"]:  # switched off a moment ago, or another server was faster
            s.loaded = False
            return
        joined = None
        if again := _again(conn, s, signs, at):
            title = None
        elif joined := _adopt(conn, s, signs, seen, severity, at):
            pass
        else:
            repo.save_incident(conn, inc, "submitted", provenance={"origin": ACTOR, "severity": severity}, org_id=s.org, scope=scope)
            conn.execute("UPDATE detections SET incident_id=%s, signs=%s, opened_at=%s, ended_at=NULL WHERE org_id=%s AND environment=%s AND data_class=%s", (inc["id"], sorted({x.key for x in signs}), at, s.org, s.environment, s.source))
            repo.add_audit(conn, s.org, inc["id"], "incident_submitted", f"Opened by the automatic detection ({s.environment}, {s.source}): {'; '.join(seen[:5])}", actor=ACTOR)
            s.incident, s.started, s.opened, s.signs = inc["id"], start, at, {x.key for x in signs}
    s.told, s.calm, s.named = {x.service for x in signs}, 0, bool(main.by)
    if again:
        alerts.later(lambda i=s.incident: alerts.send(s.org, i, "The trouble is back", alerts_lines(s, seen[:3]), emails=False))
        return
    lines, loud = _investigate(s) + _released(releases, s.started) + _changed(s), severity in alerts.LOUD or bool(joined) and joined["severity"] in alerts.LOUD
    if loud:
        head, text = _message(s, main, signs, seen, lines, {main.by} if main.by else {c.caller for c in calls if c.target == main.service} or {x.service for x in signs if x is not main and main.service.startswith("db:")})
        if joined:  # people know about it already, and somebody may be working on it
            head, text = f"More about \"{joined['title']}\": {title}", text[:-1]
        alerts.later(lambda i=s.incident: alerts.send(s.org, i, head or f"{severity.capitalize()}: {title}", alerts_lines(s, text), ask=None if joined else "/ai-agent"))
    _ask_agent(s, loud)


def _ask_agent(s: Stream, tell: bool) -> None:
    """The AI agent answers later, in a second message. Without it nothing is missing: the alarm is already out."""
    try:
        ai_agent.start(s.org, s.incident, ACTOR, told=tell)
    except RunError as e:
        log.info("ai agent not started: %s", e.code)
    except Exception as e:  # noqa: BLE001
        log.warning("ai agent not started: %s", type(e).__name__)


def alerts_lines(s: Stream, lines: list[str]) -> list[str]:
    where = f"Environment: {s.environment}" + (" (synthetic test data, not a live system)" if s.source == "synthetic" else "")
    return [where, *(redact(x)[:300] for x in lines)]


def _join(s: Stream, signs: list[Sign], causes: list[str]) -> None:
    """More signs while the incident is open. Only a separate new cause is told again: callers of a broken service fail as a matter of course."""
    new = [x for x in signs if x.key not in s.signs]
    if not new:
        return
    s.signs |= {x.key for x in new}
    with db.connect() as conn:
        conn.execute("UPDATE detections SET signs=%s WHERE org_id=%s AND environment=%s AND data_class=%s AND incident_id=%s", (sorted(s.signs), s.org, s.environment, s.source, s.incident))
        repo.add_audit(conn, s.org, s.incident, "detection_more", "Also seen: " + "; ".join(f"{_name(x.service)}: {x.text}" for x in new[:5]), actor=ACTOR)
    second = [x for x in new if x.service in causes and x.service not in s.told and x.severity in alerts.LOUD]
    s.told |= {x.service for x in new}
    if second:
        x = second[0]
        alerts.later(alerts.send, s.org, s.incident, f"A second problem: {_name(x.service)}: {SAYS[x.kind]}", alerts_lines(s, [y.text for y in second if y.service == x.service]))


def _end(s: Stream, at: datetime, why: str, message: str | None) -> None:
    with db.connect() as conn:
        done = conn.execute("UPDATE detections SET ended_at=%s WHERE org_id=%s AND environment=%s AND data_class=%s AND incident_id=%s AND ended_at IS NULL RETURNING incident_id", (at, s.org, s.environment, s.source, s.incident)).fetchone()
        if done:
            conn.execute("UPDATE incidents SET ended_at=%s WHERE id=%s AND org_id=%s", (at, s.incident, s.org))
            loud = conn.execute("SELECT provenance->>'severity' AS s, title FROM incidents WHERE id=%s", (s.incident,)).fetchone()
            repo.add_audit(conn, s.org, s.incident, "detection_ended", why, actor=ACTOR)
    iid = s.incident
    if done and message:
        cause = _investigate(s)  # the whole course, with the recovery
        if loud["s"] in alerts.LOUD:
            cause = [] if s.named else cause  # not another name than in the first message
            alerts.later(alerts.send, s.org, iid, message, alerts_lines(s, [loud["title"], *cause, "The cause is still worth a look."]))
    s.incident = s.started = s.opened = None
    s.signs, s.told, s.hits, s.calm, s.unclear = set(), set(), {}, 0, False
    s.named = False


def step(s: Stream, at: datetime) -> None:
    """One look at one environment. Runs in a worker thread."""
    if not s.loaded:
        _load(s)
    if not s.watch:
        s.said, s.hits = "off", {}
        return
    if s.incident and at - s.started > GIVE_UP:
        _end(s, at, "Still going on after 5 hours. The automatic detection stopped comparing, because too much time has passed since normal work.", None)
    if not runs._turn.acquire(timeout=5):  # an investigation needs the memory: next minute again
        return
    try:
        signs, e, sig = look(s, at)
        causes = _causes(e, sig) if signs else []
    finally:
        runs._turn.release()
    s.looked = at
    s.hits = {x.key: s.hits.get(x.key, 0) + 1 for x in signs}
    sure = [x for x in signs if s.hits[x.key] >= CONFIRM]
    if not s.incident:
        s.said = "trouble" if sure else "suspicious" if signs else "learning" if not sig.compared else "ok"
        if sure:
            _open(s, signs, causes, at, e.releases, e.facts.calls)
        return
    s.said = "trouble"
    if sure:
        _join(s, sure, causes)
    silent = {x.service for x in signs if x.kind == "silent"} | {k.split("|")[0] for k in s.signs if k.endswith("|silent") and not any(c.service == k.split("|")[0] and c.last and at - c.last < timedelta(minutes=2) for c in e.coverage)}
    s.calm = s.calm + 1 if not signs and all(_over(k, e, sig, silent, at) for k in s.signs) else 0
    if s.calm >= CALM:
        _end(s, at, "The signs are gone: the last five minutes look normal again.", "Working again")
        s.said = "ok"
    elif s.unclear and at - s.opened >= SECOND_LOOK:
        lines = _investigate(s)
        if not s.unclear:
            alerts.later(lambda i=s.incident: alerts.send(s.org, i, "A suspected cause was found", alerts_lines(s, lines + _changed(s)), emails=False))
        s.unclear = False  # once is enough; a person can start more


def round_once(at: datetime | None = None) -> None:
    with _lock:
        todo = list(_streams.items())
    for k, s in todo:
        now = at or _now()
        if now - s.seen > FORGET:  # nothing arrives any more: what is left is known, and the database may sleep
            try:
                if not s.loaded:
                    _load(s)
                if s.incident:
                    _end(s, now, "Nothing arrived for an hour, so the automatic detection stopped watching.", None)
                with _lock:
                    _streams.pop(k, None)
            except Exception as e:  # noqa: BLE001
                log.warning("detection could not end: %s", type(e).__name__)
            continue
        try:
            step(s, now)
        except (RunError, retrieval.Stopped) as e:
            s.said = "too much data" if getattr(e, "code", "") in ("too_much_data", "too_slow") else s.said
            log.warning("detection: %s", getattr(e, "code", "stopped"))
        except Exception as e:  # noqa: BLE001  one company's trouble must not stop the others
            s.loaded = False  # what was saved counts, not what was meant to be saved
            log.warning("detection failed: %s", type(e).__name__)


async def watch_forever() -> None:
    global _since
    forget()
    _since = _now()
    await asyncio.sleep(FIRST_S)
    while True:
        start = time.monotonic()
        await run_in_threadpool(round_once)
        with _lock:  # a first sign is looked at again soon, so that people hear of it earlier
            pause = SOON_S if any(s.said == "suspicious" for s in _streams.values()) else EVERY_S
        await asyncio.sleep(max(5.0, pause - (time.monotonic() - start)))


# ---------- the page ----------

def overview(conn, org: str) -> list[dict]:
    rows = conn.execute("""SELECT c.environment, c.data_class, coalesce(d.watch, true) AS watch, d.incident_id, d.ended_at FROM
                           (SELECT DISTINCT environment, data_class FROM telemetry_connections WHERE org_id=%s AND revoked_at IS NULL AND data_class <> 'historical') c
                           LEFT JOIN detections d ON d.org_id=%s AND d.environment=c.environment AND d.data_class=c.data_class ORDER BY 1, 2""", (org, org)).fetchall()
    out = []
    for r in rows:
        s = known(org, r["environment"], r["data_class"])
        trouble = bool(r["incident_id"] and not r["ended_at"])
        out.append({"environment": r["environment"], "source": r["data_class"], "watch": r["watch"], "incidentId": r["incident_id"] if trouble else None, "last": s.looked.isoformat() if s and s.looked else None,
                    "state": "off" if not r["watch"] else "trouble" if trouble else s.said if s else "no data"})
    return out


def switch(conn, org: str, environment: str, source: str, on: bool) -> bool:
    if not conn.execute("SELECT 1 FROM telemetry_connections WHERE org_id=%s AND environment=%s AND data_class=%s LIMIT 1", (org, environment, source)).fetchone():
        return False
    if not on:
        conn.execute("UPDATE incidents i SET ended_at=now() FROM detections d WHERE d.org_id=%s AND d.environment=%s AND d.data_class=%s AND d.ended_at IS NULL AND i.id=d.incident_id AND i.org_id=d.org_id", (org, environment, source))
    conn.execute("""INSERT INTO detections (org_id,environment,data_class,watch) VALUES (%s,%s,%s,%s)
                    ON CONFLICT (org_id,environment,data_class) DO UPDATE SET watch=EXCLUDED.watch, ended_at=CASE WHEN EXCLUDED.watch THEN detections.ended_at ELSE coalesce(detections.ended_at, CASE WHEN detections.incident_id IS NOT NULL THEN now() END) END""", (org, environment, source, on))
    return True


def reload(org: str, environment: str, source: str) -> None:
    """After a switch was saved: the next look reads it."""
    if s := known(org, environment, source):
        with _lock:
            _streams[org, environment, source] = Stream(org, environment, source, s.seen, s.refused)
