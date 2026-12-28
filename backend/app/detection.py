"""Automatic detection: AEGIS looks at the telemetry that a company sends, once a minute, and opens an incident by itself.

- It uses the rules of the investigation (intelligence/anomalies.py) without changing them, and is stricter: more failures are needed, the same sign
  must be there in two looks in a row, and trouble that was there before does not count. Every service is judged by the same rules; no name is special.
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

from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from . import ai_agent, alerts, changes, db, repo, webhook
from .core import redact
from .intelligence import anomalies, dependencies, retrieval, run as runs, scoring
from .intelligence.errors import RunError
from .intelligence.scope import LEAD, Scope

log = logging.getLogger("aegis.detection")
ACTOR = "AEGIS automatic detection"
EVERY_S, FIRST_S, LOOK_S, MAX_STREAMS = 60, 20, 20, 50
NOW, NORMAL = timedelta(minutes=5), timedelta(minutes=30)
CONFIRM, CALM = 2, 2                # looks in a row
SECOND_LOOK = timedelta(minutes=5)  # after opening, when the cause was not clear yet
SAME_INCIDENT = timedelta(minutes=30)
SAME_ALERT = timedelta(minutes=15)  # an alert this long before is about the same trouble
GIVE_UP = timedelta(hours=5)        # an investigation covers at most 6 hours
SILENT, FORGET = timedelta(minutes=4), timedelta(hours=1)
REGULAR = 29                        # of 30 minutes with data: only then is silence strange
# Stricter than the investigation, which may report every small sign because a person already asked.
FAILS, FAIL_SHARE, FAIL_SHARE_NEW = 5, 0.05, 0.20  # NEW: there is no normal time to compare with
SLOW, SLOW_SHARE, SLOW_REQUESTS, SLOW_REQUESTS_BLIND = 5, 0.10, 20, 100  # BLIND: only a histogram, so the number of slow requests is not known
LINES = 10

SAYS = {"errors": "requests fail", "latency": "answers are slow", "health": "is not reachable", "silent": "stopped sending data", "crash": "crashed", "memory": "memory is nearly full", "cpu": "uses much more CPU than usual",
        "logs": "writes many new errors", "database": "database trouble"}
ORDER = ("health", "crash", "errors", "database", "silent", "memory", "latency", "logs", "cpu")
RANK = {"critical": 0, "high": 1, "medium": 2}


@dataclass(frozen=True)
class Sign:
    service: str
    kind: str
    text: str
    severity: str
    began: datetime | None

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
    looked: datetime | None = None
    said: str = "waiting"


_streams: dict[tuple[str, str, str], Stream] = {}
_lock = threading.Lock()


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


def forget() -> None:
    with _lock:
        _streams.clear()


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
    if s.refused and at - s.refused < NORMAL:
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
    severity = "high" if s.source == "live" or not everything else "medium"  # a test shop that was switched off is no alarm
    return [Sign(r["service"], "silent", f"No data since {r['last']:%H:%M} UTC, after data in every minute" + (". Nothing arrives from this environment at all: the platform or its sender has stopped" if everything else ""), severity, r["last"]) for r in quiet]


def look(s: Stream, at: datetime):
    """The strong signs of the last minutes, and what else was seen (to know when it is over)."""
    e = retrieval.read(s.org, _scope(s, at), retrieval.Control(LOOK_S))
    sig = anomalies.find(e)
    found = [Sign(x.service, x.kind, x.text, severity, x.began) for kinds in sig.abnormal.values() for x in kinds.values() if (severity := _loud(e, x))]
    return found + _silent(s, at), e, sig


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
    return f"the database {service[3:]}" if anomalies.is_database(service) else service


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


def _open(s: Stream, signs: list[Sign], causes: list[str], at: datetime, releases=()) -> None:
    title, main = _title(signs, causes)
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
    s.told, s.calm = {x.service for x in signs}, 0
    if again:
        alerts.later(lambda i=s.incident: alerts.send(s.org, i, "The trouble is back", alerts_lines(s, seen[:3]), emails=False))
        return
    lines, loud = _investigate(s) + _released(releases, s.started) + _changed(s), severity in alerts.LOUD or bool(joined) and joined["severity"] in alerts.LOUD
    if loud:
        head, more = (f"More about \"{joined['title']}\": {title}", []) if joined else (f"{severity.capitalize()}: {title}", ["Nobody is working on it yet. Open it and choose \"I'm on it\"."])
        alerts.later(alerts.send, s.org, s.incident, head, alerts_lines(s, [*seen[:3], *lines, *more]))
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
            alerts.later(alerts.send, s.org, iid, message, alerts_lines(s, [loud["title"], *cause, "The cause is still worth a look."]))
    s.incident = s.started = s.opened = None
    s.signs, s.told, s.hits, s.calm, s.unclear = set(), set(), {}, 0, False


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
            _open(s, signs, causes, at, e.releases)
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
    forget()
    await asyncio.sleep(FIRST_S)
    while True:
        start = time.monotonic()
        await run_in_threadpool(round_once)
        await asyncio.sleep(max(5.0, EVERY_S - (time.monotonic() - start)))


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
