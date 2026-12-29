"""The live map: what a company's platform consists of and how each part is doing right now. Plain code, no model, for any kind of platform.

- Everything on it comes from the company's own data. Arrows come only from traces; the website box comes from the live check.
- It knows five kinds of parts besides visitors: website, service, database, queue, and another service that sends no data itself. No name is special.
- A call that nobody answered belongs to the service that answers at the same address otherwise. This is how a stopped service stays on the map.
- It only reads, and it opens no incident: that is the work of detection.py. A sign that the map cannot measure (silence, a crash, memory) is taken from there."""
from __future__ import annotations

import ipaddress
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from . import detection, live_checks
from .intelligence.retrieval import FAILED, PEER
from .intelligence.settings import slower

WINDOW, NOW = timedelta(minutes=30), timedelta(minutes=5)
LATE = timedelta(seconds=90)  # the caller's own step can arrive after the step it called
MAX_SPANS, KEEP_S, MAX_KEPT = 60_000, 10, 200
FAILS, SHARE, REQUESTS = detection.FAILS, detection.FAIL_SHARE, 20
VISITORS = "visitors"
UNMEASURED = {"health": "not reachable", "crash": "crashed", "silent": "no data", "memory": "memory full", "logs": "many errors", "cpu": "CPU high"}  # most serious first

_PORT = "coalesce(r.attributes->>'server.port', r.attributes->>'net.peer.port', substring(coalesce(r.attributes->>'url.full', r.attributes->>'http.url') FROM '^[a-z]+://[^/?#]*:([0-9]{1,5})'))"
_MS = "percentile_cont(0.95) WITHIN GROUP (ORDER BY dur)"
_COUNTS = f"""count(*) AS n, count(*) FILTER (WHERE fresh) AS now, count(*) FILTER (WHERE fresh AND failed) AS bad, count(*) FILTER (WHERE NOT fresh) AS before, max(ts) AS last,
              {_MS} FILTER (WHERE fresh AND NOT failed) AS ms, {_MS} FILTER (WHERE NOT fresh AND NOT failed) AS usual"""
_QUERY = f"""
WITH s AS MATERIALIZED (
  SELECT r.trace_id, r.span_id, r.parent_span_id, r.service, r.ts, r.duration_ms AS dur, coalesce({FAILED}, false) AS failed, coalesce(r.attributes->>'span.kind', '') AS kind,
         coalesce(r.attributes->>'db.system.name', r.attributes->>'db.system') AS db, r.attributes->>'messaging.system' AS queue, coalesce({PEER}, r.attributes->>'net.peer.name') AS host, {_PORT} AS port, r.ts >= %(fresh)s AS fresh
  FROM telemetry_records r WHERE r.org_id=%(org)s AND r.kind='span' AND r.environment=%(env)s AND r.data_class=%(cls)s AND r.ts >= %(from)s AND r.ts < %(at)s ORDER BY r.ts DESC LIMIT {MAX_SPANS}),
j AS MATERIALIZED (
  SELECT s.*, p.span_id IS NOT NULL AS known, p.service AS caller, p.kind AS ckind, p.db AS cdb, p.host AS chost, p.port AS cport, p.failed AS cfailed, p.dur AS cdur
  FROM s LEFT JOIN s p ON p.trace_id=s.trace_id AND p.span_id=s.parent_span_id AND p.span_id<>s.span_id),
answered AS (SELECT DISTINCT trace_id, parent_span_id AS span_id FROM j WHERE known AND caller<>service),
parts AS (
  SELECT 'call' AS what, caller AS a, service AS b, NULL::text AS db, NULL::text AS queue, chost AS host, cport AS port, ts, fresh, failed OR cfailed AS failed, coalesce(cdur, dur) AS dur FROM j WHERE known AND caller<>service
  UNION ALL
  SELECT 'open', j.service, NULL, j.db, j.queue, j.host, j.port, j.ts, j.fresh, j.failed, j.dur FROM j LEFT JOIN answered n USING (trace_id, span_id)
  WHERE n.span_id IS NULL AND (j.kind IN ('client', 'producer') OR j.db IS NOT NULL) AND NOT (j.known AND j.caller=j.service AND (j.ckind IN ('client', 'producer') OR j.cdb IS NOT NULL))
  UNION ALL
  SELECT 'entry', NULL, service, NULL, CASE WHEN kind='consumer' THEN queue END, NULL, NULL, ts, fresh, failed, dur FROM j WHERE kind IN ('server', 'consumer') AND NOT known AND (parent_span_id IS NULL OR ts < %(late)s)
  UNION ALL
  SELECT 'own', NULL, service, NULL, NULL, NULL, NULL, ts, fresh, failed, dur FROM j WHERE kind IN ('server', 'consumer'))
SELECT what, a, b, db, queue, host, port, {_COUNTS}, (SELECT count(*) FROM s) AS spans FROM parts GROUP BY 1, 2, 3, 4, 5, 6, 7"""


def _private(host: str) -> bool:
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return "." not in host


class _Tally:
    """Several counts of the same thing as one. The 95% times cannot be added up, so the slowest one with enough requests counts."""

    def __init__(self):
        self.now = self.bad = self.before = self.n = 0
        self.last, self.ms, self.usual, self.slow = None, None, None, False

    def add(self, r: dict) -> None:
        self.now, self.bad, self.before, self.n = self.now + r["now"], self.bad + r["bad"], self.before + r["before"], self.n + r["n"]
        self.last = max(filter(None, (self.last, r["last"])), default=None)
        slow = r["now"] - r["bad"] >= REQUESTS and r["before"] >= REQUESTS and r["ms"] is not None and r["usual"] is not None and slower(r["ms"], r["usual"])
        if r["ms"] is not None and (self.ms is None or (slow, r["ms"]) > (self.slow, self.ms)):
            self.ms, self.usual, self.slow = r["ms"], r["usual"], slow

    @property
    def failing(self) -> bool:
        return self.bad >= FAILS and self.bad >= SHARE * self.now


def _calls(rows: list[dict], services: set[str]) -> tuple[dict, dict]:
    """The arrows with their counts, and the kind of every part that sends no data itself."""
    at: dict = defaultdict(lambda: defaultdict(int))  # who usually answers at this address
    for r in rows:
        if r["what"] == "call" and r["host"]:
            at[r["a"], r["host"], r["port"]][r["b"]] += r["n"]
    edges, kinds = defaultdict(_Tally), {}
    total = {r["b"]: r["n"] for r in rows if r["what"] == "own"}
    entries: dict = defaultdict(int)
    for r in rows:
        if r["what"] == "entry" and not r["queue"]:
            entries[r["b"]] += r["n"]
    for r in rows:
        if r["what"] == "call":
            edges[r["a"], r["b"]].add(r)
        elif r["what"] == "entry":
            if r["queue"]:
                kinds[f"queue:{r['queue']}"] = "queue"
                edges[f"queue:{r['queue']}", r["b"]].add(r)
            elif entries[r["b"]] >= 0.01 * total.get(r["b"], 0):  # fewer are steps whose caller was not received
                edges[VISITORS, r["b"]].add(r)
        elif r["what"] == "open":
            host, short = r["host"], (r["host"] or "").split(".")[0]
            usual = at.get((r["a"], host, r["port"]))
            if r["db"]:
                target, kind = f"db:{r['db']}", "database"
            elif usual:
                target, kind = max(usual, key=usual.get), None
            elif host in services or short in services:
                target, kind = host if host in services else short, None
            elif r["queue"]:
                target, kind = f"queue:{r['queue']}", "queue"
            elif host:
                target, kind = f"{host}:{r['port']}" if _private(host) and r["port"] else host, "other"
            else:
                continue
            if target != r["a"]:
                if kind:
                    kinds[target] = kind
                edges[r["a"], target].add(r)
    return edges, kinds


def _percent(bad: int, all_: int) -> str:
    return f"{max(1, round(100 * bad / all_))}%"


def _ms(v: float) -> str:
    return f"{v / 1000:.1f} s" if v >= 1000 else f"{v:.0f} ms"


def _node(name: str, kind: str, views: list[_Tally], sign: tuple[str, str] | None, seen: datetime | None, at: datetime) -> dict:
    """What can be said about one part. The view with the most trouble counts: the part itself, or those who call it."""
    failing = max((v for v in views if v.failing), key=lambda v: v.bad / v.now, default=None)
    slow = max((v for v in views if v.slow), key=lambda v: v.ms / max(v.usual, 1), default=None)
    now, last = max((v.now for v in views), default=0), max(filter(None, [seen, *(v.last for v in views)]), default=None)
    out = {"id": name, "kind": kind, "requests": now, "last": last.isoformat() if last else None}
    if failing:
        return out | {"state": "trouble", "short": f"{_percent(failing.bad, failing.now)} fail", "text": f"{failing.bad:,} of {failing.now:,} requests failed in the last 5 minutes."}
    if sign:
        return out | {"state": "trouble", "short": sign[0], "text": f"AEGIS found: {sign[1]}."}
    if slow:
        return out | {"state": "trouble", "short": f"slow, {_ms(slow.ms)}", "text": f"Slow: 95% of the requests took up to {_ms(slow.ms)}. Before it was {_ms(slow.usual)}."}
    if now:
        few = max(v.bad for v in views)
        return out | {"state": "ok", "short": "works", "text": f"{now:,} requests in the last 5 minutes. " + (f"{few:,} of them failed, too few to call it trouble." if few else "None of them failed.")}
    if seen and at - seen < NOW:
        return out | {"state": "ok" if not views else "quiet", "short": "sends data" if not views else "not used now", "text": "It sends data. " + ("Without traces AEGIS cannot see who calls it." if not views else "Nobody used it in the last 5 minutes.")}
    return out | {"state": "quiet", "short": "no data now" if kind == "service" else "not used now", "text": "Nothing arrived from it in the last 5 minutes." if kind == "service" else "Nobody used it in the last 5 minutes."}


def _signs(conn, org: str, env: str, cls: str) -> tuple[str | None, dict[str, tuple[str, str]]]:
    r = conn.execute("SELECT incident_id, signs FROM detections WHERE org_id=%s AND environment=%s AND data_class=%s AND incident_id IS NOT NULL AND ended_at IS NULL", (org, env, cls)).fetchone()
    if not r:
        return None, {}
    found = [k.split("|") for k in r["signs"]]
    order = {k: i for i, k in enumerate(UNMEASURED)}
    return r["incident_id"], {s: (UNMEASURED[k], detection.SAYS[k]) for s, k in sorted((x for x in found if x[1] in order), key=lambda x: -order[x[1]])}


def _build(conn, org: str, env: str, cls: str, at: datetime) -> dict:
    rows = conn.execute(_QUERY, {"org": org, "env": env, "cls": cls, "from": at - WINDOW, "fresh": at - NOW, "late": at - LATE, "at": at + timedelta(minutes=1)}).fetchall()
    seen = {r["service"]: r["last"] for r in conn.execute("""SELECT s.service, max(s.last_received_at) AS last FROM telemetry_sources s JOIN telemetry_connections c ON c.id=s.connection_id AND c.org_id=s.org_id
                                                             WHERE s.org_id=%s AND c.environment=%s AND c.data_class=%s AND s.accepted > 0 AND s.last_received_at > %s GROUP BY 1""", (org, env, cls, at - timedelta(days=1))).fetchall()}
    incident, signs = _signs(conn, org, env, cls)
    services = set(seen) | {r[k] for r in rows for k in ("a", "b") if r[k]}
    edges, kinds = _calls(rows, services)
    own: dict = defaultdict(_Tally)
    for r in rows:
        if r["what"] == "own":
            own[r["b"]].add(r)
    nodes = []
    for name in sorted(services | set(kinds)):
        views = [t for (_, b), t in edges.items() if b == name] + ([own[name]] if name in own else [])
        nodes.append(_node(name, kinds.get(name, "service") if name not in services else "service", views, signs.get(name), seen.get(name), at))
    if any(a == VISITORS for a, _ in edges):
        nodes.insert(0, {"id": VISITORS, "kind": "visitors", "state": "ok", "short": "", "text": "People and programs that call this platform from outside.", "requests": sum(t.now for (a, _), t in edges.items() if a == VISITORS), "last": None})
    return {"incidentId": incident, "nodes": nodes, "shortened": bool(rows) and rows[0]["spans"] >= MAX_SPANS,
            "edges": [{"from": a, "to": b, "calls": t.now, "errors": t.bad, "ms": round(t.ms) if t.ms is not None else None, "bad": t.failing} for (a, b), t in sorted(edges.items())]}


def _websites(conn, org: str) -> list[dict]:
    out = []
    for c in conn.execute("SELECT id,name,url,state,incident_id FROM live_checks WHERE org_id=%s ORDER BY created_at", (org,)).fetchall():
        r, down = live_checks.last(str(c["id"])), c["state"] == "down"
        out.append({"id": f"website:{c['id']}", "name": c["name"], "kind": "website", "requests": 0, "last": r.at.isoformat() if r else None, "incidentId": c["incident_id"] if down else None,
                    "state": "trouble" if down else "ok" if r and r.ok else "quiet", "short": "does not open" if down else "opens" if r and r.ok else "being checked" if r else "not checked",
                    "text": f"{c['url']}. " + (f"Last check: {r.said}, {r.ms} ms." if r else "AEGIS opens it once a minute, like a visitor.")})
    return out


def _deepest(nodes: list[dict], edges: list[dict]) -> list[str]:
    """Parts in trouble that call no other part in trouble. A hint where to look first, no diagnosis."""
    bad = {n["id"] for n in nodes if n["state"] == "trouble"}
    return sorted(b for b in bad if not any(e["from"] == b and e["to"] in bad and e["to"] != b for e in edges))


_kept: dict[tuple, tuple[float, dict]] = {}
_lock = threading.Lock()


def forget() -> None:
    with _lock:
        _kept.clear()


def read(conn, org: str, env: str = "", cls: str = "", at: datetime | None = None) -> dict:
    """The map of one environment. Without a choice: the one that sent data last."""
    at = at or datetime.now(timezone.utc)
    places = [{"environment": r["environment"], "source": r["data_class"], "last": r["last"]} for r in conn.execute(
        "SELECT environment, data_class, max(last_received_at) AS last FROM telemetry_connections WHERE org_id=%s AND revoked_at IS NULL AND data_class <> 'historical' GROUP BY 1, 2 ORDER BY max(last_received_at) DESC NULLS LAST, 1, 2", (org,)).fetchall()]
    place = next((p for p in places if (p["environment"], p["source"]) == (env, cls)), places[0] if places else None)
    part = {"incidentId": None, "nodes": [], "edges": [], "shortened": False}
    if place and place["last"]:
        k = org, place["environment"], place["source"]
        with _lock:
            kept = _kept.get(k)
        if kept and time.monotonic() - kept[0] < KEEP_S:
            part = kept[1]
        else:
            part = _build(conn, *k, at)
            with _lock:
                if len(_kept) >= MAX_KEPT:
                    _kept.clear()
                _kept[k] = time.monotonic(), part
    sites = _websites(conn, org)
    nodes, edges = [*part["nodes"]], [*part["edges"]]
    if sites:
        if not any(n["id"] == VISITORS for n in nodes):
            nodes.insert(0, {"id": VISITORS, "kind": "visitors", "state": "ok", "short": "", "text": "People and programs that call this platform from outside.", "requests": 0, "last": None})
        nodes[1:1] = sites
        edges += [{"from": VISITORS, "to": s["id"], "calls": 0, "errors": 0, "ms": None, "bad": s["state"] == "trouble"} for s in sites]
    return {"at": at.isoformat(), "nodes": nodes, "edges": edges, "deepest": _deepest(nodes, edges), "incidentId": part["incidentId"] or next((s["incidentId"] for s in sites if s["incidentId"]), None), "shortened": part["shortened"],
            "place": {"environment": place["environment"], "source": place["source"]} if place else None, "places": [{"environment": p["environment"], "source": p["source"]} for p in places],
            "data": "none" if not place or not place["last"] else "arriving" if at - place["last"] < NOW else "stopped", "traces": any(e["from"] != VISITORS or not e["to"].startswith("website:") for e in edges)}
