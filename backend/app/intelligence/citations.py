"""Connects every statement of a result with the items that a snapshot saves for it.

Two kinds of items: originals (single records R and traces T, with a checksum of what was received) and values that were calculated from many
records (all other letters, each with the number of records, examples and a checksum over all their ids). A statement without an item is an
error of the program: then nothing is saved."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import datetime
from statistics import median

from . import retrieval
from .anomalies import Signals
from .evidence import EvidenceSet, Ref
from .settings import SCORING_SHA

MAX_ORIGINALS, MAX_CITED = 150, 12
FORMULAS = {  # list in the snapshot -> letter of its items, how the values are calculated
    "about": ("I", "The incident, its time windows and what was read"),
    "requests": ("Q", "Requests, server errors and client errors per service, window and source: the increase of the counters or histograms, or the number of server spans. p95Ms: 95th percentile over the window"),
    "steps": ("S", "Entry steps per service and window: all, failed (status error or code 5xx, never 4xx), slow (compared with the normal time of the same step), not reachable, 95th percentile"),
    "tracePatterns": ("P", "Failed or slow requests that look alike, with the services where the failure starts and the share of every service"),
    "traceChains": ("W", "Requests in which a failed or slow step of the first service lies inside one of the last service"),
    "calls": ("D", "Calls of one service to another: the caller's step is the parent, or the caller names a target that sent nothing"),
    "logPatterns": ("L", "Error lines with the same text after numbers and ids are replaced"),
    "readings": ("M", "Readings of one metric series in one window: median, lowest, highest. CPU: increase per second"),
    "coverage": ("B", "Records per service, kind of signal and window"),
    "traces": ("N", "Stored traces per window: all, failed, and those with a missing parent"),
    "gaps": ("G", "More than three missing readings in a row"),
    "points": ("C", "Points of one candidate = O + F + K + T + C - E - N - L, between 0 and 100. O = 35 x share of the failed requests (or of the extra time) that starts there, C = 15 x share of the requests that pass through it, E = 30 x explained / bad steps. The rules are in settings.scoring"),
}


def _t(x: datetime | None) -> str | None:
    return x.isoformat() if x else None


def _sha(ids) -> str:
    return hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest()


def _ref(r: Ref) -> dict:
    return {"records": r.count, "examples": list(r.ids[:5]), "sha256": r.sha256}


def tables(e: EvidenceSet, incident: dict, analysis: dict) -> dict[str, list[dict]]:
    """All calculated values of a run. Each gets its id here, always in the same order."""
    s, f = e.scope, e.facts
    share = e.request_coverage
    out = {
        "about": [{"incidentId": incident["id"], "reportedStart": _t(s.start), "reportedEnd": None if s.open else _t(s.end), "createdAt": _t(incident.get("createdAt")), "readAt": _t(s.read_at), "records": e.records, "windows": {n: [_t(a), _t(b)] for n, a, b in s.windows()}}],
        "requests": _requests(e),
        "steps": [{"of": x.owner, "window": x.window, "seenBy": x.seen_by, "total": x.total, "failed": x.failed, "slow": x.slow, "notReachable": x.unreachable, "p95Ms": x.p95_ms, "examples": list(x.ids), "sha256": x.sha256} for x in f.steps],
        "tracePatterns": [{"requests": p.requests, "failed": p.failed, "slow": p.slow, "origins": list(p.origins), "slowBy": list(p.slow_by), "first": _t(p.first), "last": _t(p.last),
                           "shares": [{"of": x.owner, "badSteps": x.bad_steps, "explained": x.explained, "extraMs": round(x.extra_ms, 3), "notComparedMs": round(x.unknown_ms, 3)} for x in p.shares], "examples": list(p.examples), "sha256": p.sha256} for p in f.patterns],
        "traceChains": [{"path": list(c.path), "requests": c.requests, "examples": list(c.examples), "sha256": c.sha256} for c in f.chains],
        "calls": [{"caller": c.caller, "target": c.target, "window": c.window, "targetSentData": c.observed, "calls": c.calls, "failed": c.failed, "requests": c.requests, "examples": list(c.examples), "sha256": c.sha256} for c in f.calls],
        "logPatterns": [{"service": p.service, "window": p.window, "pattern": p.pattern, "count": p.count, "first": _t(p.first), "last": _t(p.last), "example": p.example, "ref": _ref(p.ref)} for p in e.log_patterns],
        "readings": _readings(e),
        "coverage": [{"service": x.service, "signal": x.signal, "window": x.window, "status": x.status, "records": x.count, "first": _t(x.first), "last": _t(x.last), "arrivalTimeUsed": x.arrival_time, "usuallySent": x.usual} for x in e.coverage],
        "traces": [{"window": t.window, "stored": t.total, "failed": t.failed, "incomplete": t.incomplete} for t in e.trace_counts] + [{"window": "incident", "requestsStored": share.stored, "requestsCounted": share.counted, "share": share.share}],
        "gaps": [{"service": g.service, "metric": g.metric, "start": _t(g.start), "end": _t(g.end), "missingReadings": g.missing, "everySeconds": g.every_s} for g in e.gaps[:100]],
        "points": [{"problem": p["problem"], "service": c["service"], "rulesSha256": SCORING_SHA, "requests": p["requests"], "failedRequests": p["failedRequests"], "slowRequests": p["slowRequests"], "passingThrough": c["requests"], "originFailed": c["originFailed"], "originSlow": c["originSlow"],
                    "badSteps": c["badSteps"], "explainedSteps": c["explainedSteps"], "parts": c["parts"], "points": c["points"]} for p in analysis["problems"] for c in p["candidates"]],
    }
    for name, rows in out.items():
        for n, r in enumerate(rows, 1):
            r["id"] = f"{FORMULAS[name][0]}{n}"
    return out


def _requests(e: EvidenceSet) -> list[dict]:
    """Several minutes have several checksums, so they are hashed together."""
    groups: dict = defaultdict(list)
    for r in e.requests:
        groups[r.service, r.window, r.source].append(r)
    p95 = {(x.service, x.window, "histogram"): x.p95_ms for x in e.latency}
    out = []
    for key, g in sorted(groups.items()):
        ids = [i for r in g for i in r.ref.ids]
        out.append({"service": key[0], "window": key[1], "countedBy": key[2], "requests": round(sum(r.total for r in g), 3), "serverErrors": round(sum(r.server_errors for r in g), 3), "clientErrors": round(sum(r.client_errors for r in g), 3), "p95Ms": p95.get(key),
                    "minutes": len(g), "ref": {"records": sum(r.ref.count for r in g), "examples": ids[:5], "sha256": hashlib.sha256("".join(r.ref.sha256 for r in g).encode()).hexdigest()}})
    return out


def _readings(e: EvidenceSet) -> list[dict]:
    groups: dict = defaultdict(list)
    for r in e.readings:
        groups[r.service, r.measure, r.name, r.labels, r.window].append(r)
    out = []
    for (service, measure, name, labels, window), g in sorted(groups.items()):
        ids, v = sorted({i for r in g for i in r.ids}), [r.value for r in g]
        out.append({"service": service, "measure": measure, "metric": name, "labels": dict(labels), "window": window, "readings": len(g), "median": round(median(v), 6), "lowest": round(min(v), 6), "highest": round(max(v), 6), "first": _t(g[0].at), "last": _t(g[-1].at),
                    "ref": {"records": len(ids), "examples": ids[:5], "sha256": _sha(ids)}})
    return out


class Book:
    """First every statement says what it rests on, then the items are chosen: the most important originals of every statement come first."""

    def __init__(self, e: EvidenceSet, sig: Signals, incident: dict, analysis: dict):
        self.e, self.sig, self.a, self.tables = e, sig, analysis, tables(e, incident, analysis)
        self.asked: list[tuple[dict, list]] = []  # statement, what it rests on
        t = self.tables
        self.at = {
            "steps": self._by(t["steps"], "of"), "requests": self._by(t["requests"], "service"), "calls": self._by(t["calls"], "caller", "target"), "coverage": self._by(t["coverage"], "service", "signal"),
            "readings": self._by(t["readings"], "service", "measure"), "points": self._by(t["points"], "problem"), "point": self._by(t["points"], "problem", "service"),
        }
        self.patterns = {id(p): r["id"] for p, r in zip(e.facts.patterns, t["tracePatterns"])}
        self.series = {i: (r.service, r.measure, r.name, r.labels) for r in e.readings for i in r.ids}
        self.lines = {(p.service, p.pattern, p.window): r["id"] for p, r in zip(e.log_patterns, t["logPatterns"])}
        self.pattern_of = {i: (p.service, p.pattern) for p in e.log_patterns for i in p.ref.ids}

    @staticmethod
    def _by(rows, *keys) -> dict:
        out: dict = defaultdict(list)
        for r in rows:
            out[tuple(r[k] for k in keys)].append(r)
        return out

    # ---------- what a statement rests on ----------
    def ids(self, table: str, *key, window=("incident", "earlier", "lead"), n: int = 6) -> list:
        rows = self.at[table].get(key, [])
        return [("item", r["id"]) for r in sorted((r for r in rows if r.get("window", "incident") in window), key=lambda r: window.index(r.get("window", "incident")))][:n]

    def signal(self, o: str, kind: str) -> list:
        x = self.sig.of(o).get(kind)
        if not x:
            return self.service(o)
        out = []
        if x.data == "logs":
            key = self.pattern_of.get(x.ids[0]) if x.ids else None
            out = [("item", self.lines[(*key, w)]) for w in ("incident", "earlier", "lead") if key and (*key, w) in self.lines]
        elif kind in ("cpu", "memory", "health") or kind == "database" and x.exhausted:
            wanted = {self.series[i] for i in x.ids if i in self.series}
            out = [("item", r["id"]) for r in self.tables["readings"] if (r["service"], r["measure"], r["metric"], tuple(sorted(r["labels"].items()))) in wanted]
        else:
            out = self.ids("requests", o) if x.data == "metrics" else self.ids("steps", o)
        return [*out[:6], *(("record", i, n) for n, i in enumerate(x.ids))]

    def service(self, o: str) -> list:
        """What is known about its requests, or how much it sent. A part that sends nothing itself, like a database, and was not called during the incident: the calls before it."""
        now = self.ids("steps", o, window=("incident",)) or self.ids("requests", o, window=("incident",)) or [c for s in ("traces", "metrics", "logs") for c in self.ids("coverage", o, s, window=("incident",))]
        return now or self.ids("steps", o) or self.ids("requests", o) or [("item", r["id"]) for r in self.tables["calls"] if o in (r["caller"], r["target"])][:6]

    def traces(self, some) -> list:
        return [("trace", t, n) for n, t in enumerate(some)]

    def chain(self, *path) -> list:
        """The ways between two services."""
        return [("item", r["id"]) for r in self.tables["traceChains"] if (r["path"][0], r["path"][-1]) == (path[0], path[-1])][:3]

    def resolve(self, cite: tuple) -> list:
        kind, *x = cite
        if kind in ("item", "record", "trace"):
            return [cite]
        if kind == "pattern":
            return [("item", self.patterns[id(x[0])]), *self.traces(x[0].examples[:2])]
        if kind == "problem":
            return self.ids("points", x[0], n=2)
        return {"incident": lambda: [("item", "I1")], "signal": lambda: self.signal(*x), "steps": lambda: self.ids("steps", *x), "requests": lambda: self.ids("requests", *x), "readings": lambda: self.ids("readings", *x),
                "coverage": lambda: self.ids("coverage", *x), "calls": lambda: self.ids("calls", *x), "service": lambda: self.service(*x)}[kind]()

    def say(self, statement: dict, cites: list) -> None:
        self.asked.append((statement, [c for x in cites for c in self.resolve(x)]))

    # ---------- the statements of the scoring ----------
    def scoring(self) -> None:
        a = self.a
        for o in a["observed"]:
            self.say(o, [("signal", o["service"], o["signal"])])
        for p in a["problems"]:
            n = p["problem"]
            for c in p["candidates"]:
                self.say(c, self.ids("point", n, c["service"]))
                for x in (*c["supports"], *c["opposes"], *c["couldNotBeJudged"]):
                    self.say(x, self.part(n, c["service"], x))
            for c in p["causes"]:
                self.cause(n, c)
            for m in p["missing"]:
                self.say(m, [*self.ids("points", n, n=3), ("item", "N1")] if a["problems"] else [("incident",)])
        for d in a["dependencies"]:
            self.say(d, [("calls", d["caller"], d["target"])])
        for s in a["services"]:
            self.say(s, [c for k in self.sig.of(s["service"]) for c in self.signal(s["service"], k)[:2]] or self.service(s["service"]))
        for x in a["impact"]:
            self.say(x, self.effect(x["service"], x["cause"], x) if x["cause"] or x["label"] != "suspected cause" else self.ids("point", next(p["problem"] for p in a["problems"] for c in p["causes"] if c["service"] == x["service"]), x["service"]))
        observed = [c for o in a["observed"][:5] for c in self.signal(o["service"], o["signal"])[:2]]
        busiest = max(self.sig.requests, key=lambda o: (self.sig.requests[o], o), default=None)
        general = observed or (self.service(busiest) if busiest else []) or [("incident",)]
        for m in a["missing"]:
            if not any(m is x for p in a["problems"] for x in p["missing"]):
                self.say(m, general)
        self.say(a, [c for p in a["problems"] for x in p["causes"] for c in self.ids("point", p["problem"], x["service"])] or [*general, *(self.ids("points", a["problems"][0]["problem"], n=2) if a["problems"] else [])])

    def part(self, n: int, o: str, x: dict) -> list:
        points, part = self.ids("point", n, o), x["part"]
        if part in "OCE":
            return [*points, *(self.chain_into(o) if part == "E" else self.with_owner(n, o)), *self.traces(x.get("traces", ()))]
        if part in "FKT" and x.get("signals"):
            return [*(c for k in x["signals"] for c in self.signal(o, k)[:4]), *points]
        if part == "F":
            return [*(self.ids("steps", o)), *points]
        if part == "L":
            return [*(c for k in self.sig.of(o) for c in self.signal(o, k)[:3]), *points]
        if "why" in x:  # could not be judged: what is there and what is not
            return [*points, *(c for s in ("logs", "metrics", "traces") for c in self.ids("coverage", o, s, window=("incident",)))]
        return [*self.service(o), *points]

    def with_owner(self, n: int, o: str) -> list:
        return [("item", r["id"]) for r in self.tables["tracePatterns"] if o in r["origins"] or o in r["slowBy"]][:3]

    def chain_into(self, o: str) -> list:
        return [("item", r["id"]) for r in self.tables["traceChains"] if r["path"][-1] == o and r["path"][0] != o][:3]

    def cause(self, n: int, c: dict) -> None:
        o = c["service"]
        self.say(c, [*self.ids("point", n, o), *(("item", r["id"]) for r in self.tables["traces"] if r["window"] == "incident"), *(x for k in self.sig.of(o) for x in self.signal(o, k)[:2])])
        for x in c["impact"]:
            self.say(x, self.effect(x["service"], o, x))

    def effect(self, o: str, cause: str | None, x: dict) -> list:
        way = [("item", r["id"]) for r in self.tables["traceChains"] if x["path"] and r["path"] == x["path"][::-1]]
        if way:
            return [*way, *self.traces(x["traces"])]
        return [c for k in self.sig.of(o) for c in self.signal(o, k)[:3]] or self.service(o)

    # ---------- the timeline and the steps ----------
    def timeline(self) -> None:
        def walk(x):
            if isinstance(x, dict):
                if "cites" in x:
                    self.say(x, x.pop("cites"))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(self.a["timeline"])

    def steps(self, steps: list[dict]) -> None:
        a = self.a
        some = {"Missing telemetry": [("item", r["id"]) for r in self.tables["coverage"] if r["status"] == "missing" and r["usuallySent"] and r["window"] == "incident"][:10], "Gaps": [("item", r["id"]) for r in self.tables["gaps"][:10]],
                "Trace coverage": [("item", r["id"]) for r in self.tables["traces"]], "Abnormal signals": [c for o in a["observed"][:10] for c in self.signal(o["service"], o["signal"])[:1]],
                "Dependencies": [c for d in a["dependencies"][:10] for c in self.ids("calls", d["caller"], d["target"], n=1)], "Problems": [c for p in a["problems"][:5] for c in self.ids("points", p["problem"], n=2)]}
        some["Cannot be known"] = [c for x in a["timeline"]["notKnown"][:5] for c in self.ids("coverage", x["service"], x["signal"], n=2)]
        for s in steps:
            self.say(s, some.get(s["name"]) or [("incident",)])

    # ---------- choosing ----------
    def close(self) -> tuple[list[int], list[str]]:
        """Gives every statement its ids. Returns the originals that have to be fetched."""
        best: dict = {}
        for order, (_, cites) in enumerate(self.asked):
            for c in cites:
                if c[0] != "item":
                    rank = c[2] if len(c) > 2 else 0, order
                    best[c[:2]] = min(best.get(c[:2], rank), rank)
        chosen = sorted(best, key=lambda k: (best[k], k))[:MAX_ORIGINALS]
        records, traces = [k[1] for k in chosen if k[0] == "record"], [k[1] for k in chosen if k[0] == "trace"]
        self.names = {("record", i): f"R{n}" for n, i in enumerate(records, 1)} | {("trace", i): f"T{n}" for n, i in enumerate(traces, 1)}
        self.not_taken = len(best) - len(chosen)
        for statement, cites in self.asked:
            ids = list(dict.fromkeys(c[1] if c[0] == "item" else self.names[c[:2]] for c in cites if c[0] == "item" or c[:2] in self.names))[:MAX_CITED]
            if not ids:
                raise RuntimeError("a statement without evidence")  # never saved
            statement["evidence"] = ids
        return records, traces

    def originals(self, records: dict[int, dict], traces: dict[str, dict]) -> list[dict]:
        """The cited records and traces as items. Only listed fields: never the raw record."""
        out = []
        for (kind, key), name in self.names.items():
            if kind == "record":
                r = records.get(key)
                out.append({"id": name, "recordId": key, "deletedBeforeSaving": True} if r is None else {k: v for k, v in {
                    "id": name, "recordId": key, "connectionId": str(r["connection_id"]), "kind": r["kind"], "service": r["service"], "time": _t(r["ts"]), "receivedAt": _t(r["received_at"]), "traceId": r["trace_id"], "spanId": r["span_id"], "parentSpanId": r["parent_span_id"], "name": r["name"] or None,
                    "value": r["value"], "durationMs": r["duration_ms"], "severity": r["severity"], "status": r["status"], "code": r["code"], "text": r["body"][:retrieval.TEXT] or None, "textShortened": True if len(r["body"]) > retrieval.TEXT else None, "issues": r["issues"] or None, "sha256": r["sha"]}.items() if v is not None})
            else:
                r = traces.get(key)
                out.append({"id": name, "traceId": key, "deletedBeforeSaving": True} if r is None else {"id": name, "traceId": key, "kind": "trace", "time": _t(r["ts"]), "services": r["services"], "failedSteps": r["failed"], "ref": {"records": r["n"], "examples": r["ids"], "sha256": r["sha"]}})
        return out


# ---------- checking a finished snapshot ----------

def cited(result) -> set[str]:
    """All ids that the statements of a result name."""
    out: set[str] = set()
    todo = [result]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            out.update(i for i in x.get("evidence") or () if isinstance(i, str))
            out.update(x.get("snapshotItems") or ())
            todo += x.values()
        elif isinstance(x, list):
            todo += x
    return out


def held(content: dict) -> set[str]:
    return {r["id"] for name in (*FORMULAS, "evidence", "releases") for r in content.get(name) or () if isinstance(r, dict) and "id" in r}


STATEMENTS = ("observed", "problems/causes", "problems/causes/impact", "problems/candidates", "problems/candidates/supports", "problems/candidates/opposes", "problems/candidates/couldNotBeJudged", "problems/missing", "missing", "dependencies", "services", "impact",
              "timeline/events", "timeline/undated", "timeline/notKnown", "timeline/notKnown/seenByCallers", "timeline/recovery", "timeline/recovery/services", "timeline/recovery/stillHigh")


def problems(content: dict) -> list[str]:
    """What is wrong with the links of a snapshot. Empty: every statement leads to an item that is in it."""
    a, have, out = content["result"].get("analysis"), held(content), []
    if a is None:
        return ["no analysis"]
    out += [f"{i} is named but not saved" for i in sorted(cited(content["result"]) - have)]

    def at(x, path):
        rows = x if isinstance(x, list) else [x]
        if not path:
            return rows
        return [r for y in rows for r in at(y[path[0]], path[1:])]

    for path in STATEMENTS:
        out += [f"{path}: a statement without evidence" for x in at(a, path.split("/")) if not x.get("evidence")]
    if not a.get("evidence"):
        out.append("the answer has no evidence")
    for h in content["result"].get("hypotheses") or ():
        out += ["a hypothesis without evidence"] if not h["evidence"] or not all(v["item"].get("snapshotItems") for v in h["evidence"]) else []
    out += ["a step without evidence" for s in content["result"].get("steps") or () if not s.get("evidence")]
    return out

