"""The text of a snapshot: scope, windows, settings, evidence and result of one run. Plain calculations on an EvidenceSet.

Only listed fields are copied, never a raw record or a stack trace. Texts were redacted when they arrived and again when they were read."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict

from . import retrieval, settings, snapshots
from .evidence import EvidenceSet, Ref

ENGINE = settings.VERSION
PATTERNS, TRACE_PATTERNS = 50, 200  # the most frequent ones; the number left out is written down
SHORTEN = ("logPatterns", "requests", "gaps", "unknownMetrics", "openedTraces", "coverage", "tracePatterns", "traceChains", "steps")  # in this order, when a snapshot would be too large

SETTINGS = {  # everything that decides what is read; saved with its checksum in every snapshot
    "querySeconds": retrieval.QUERY_S, "readSeconds": retrieval.READ_S, "maxServices": retrieval.MAX_SERVICES, "openedTraces": retrieval.OPENED, "maxSpansPerTrace": retrieval.MAX_SPANS, "maxOpenedSpans": retrieval.MAX_OPENED_SPANS,
    "maxLogLines": retrieval.MAX_LINES, "maxLogPatterns": retrieval.MAX_PATTERNS, "maxMetricPoints": retrieval.MAX_POINTS, "maxSeries": retrieval.MAX_SERIES, "maxRows": retrieval.MAX_ROWS, "savedPatterns": PATTERNS, "metrics": retrieval.METRICS,
    "scoring": settings.SCORING,
}
SETTINGS_SHA = hashlib.sha256(json.dumps(SETTINGS, sort_keys=True).encode()).hexdigest()


def _t(x) -> str | None:
    return x.isoformat() if x else None


def _ref(r: Ref) -> dict:
    return {"records": r.count, "examples": list(r.ids[:5]), "sha256": r.sha256}


def scope(e: EvidenceSet) -> dict:
    s = e.scope
    return {"environment": s.environment, "source": s.data_class, "readAt": _t(s.read_at), "windows": {n: {"start": _t(a), "end": _t(b)} for n, a, b in s.windows()}, "openEnd": s.open, "preliminary": s.preliminary,
            "records": e.records, "recentRecords": e.recent}


def requests(e: EvidenceSet) -> list[dict]:
    """For each service and window: the requests, and who counted them. Several minutes have several checksums, so they are hashed together."""
    groups: dict = defaultdict(list)
    for r in e.requests:
        groups[r.service, r.window, r.source].append(r)
    out = []
    for (service, window, source), g in sorted(groups.items()):
        ids = [i for r in g for i in r.ref.ids]
        out.append({"service": service, "window": window, "countedBy": source, "requests": round(sum(r.total for r in g), 3), "serverErrors": round(sum(r.server_errors for r in g), 3), "clientErrors": round(sum(r.client_errors for r in g), 3),
                    "minutes": len(g), "ref": {"records": sum(r.ref.count for r in g), "examples": ids[:5], "sha256": hashlib.sha256("".join(r.ref.sha256 for r in g).encode()).hexdigest()}})
    return out


def summary(e: EvidenceSet) -> dict:
    """What was found, without any judgement."""
    c = e.request_coverage
    return {
        "services": list(e.services),
        "coverage": [{"service": x.service, "signal": x.signal, "window": x.window, "status": x.status, "records": x.count, "first": _t(x.first), "last": _t(x.last), "arrivalTimeUsed": x.arrival_time, "usuallySent": x.usual} for x in e.coverage],
        "gaps": [{"service": g.service, "metric": g.metric, "start": _t(g.start), "end": _t(g.end), "missingReadings": g.missing, "everySeconds": g.every_s} for g in e.gaps[:100]],
        "noLongerStored": list(e.expired),
        "shortened": [{"what": s.what, "used": s.used, "available": s.available} for s in e.shortened],
        "traces": [{"window": t.window, "stored": t.total, "failed": t.failed, "incomplete": t.incomplete} for t in e.trace_counts],
        "openedTraces": [t.trace_id for t in e.traces],
        "requestCoverage": {"stored": c.stored, "counted": c.counted, "share": c.share, "text": coverage_text(e)},
        "unknownMetrics": list(e.unknown_metrics[:100]),
    }


def coverage_text(e: EvidenceSet) -> str:
    c = e.request_coverage
    return "Trace coverage not known: no service counts its requests." if c.share is None else f"The stored traces cover about {round(c.share * 100)}% of the requests."


def counted(e: EvidenceSet) -> dict:
    """What the database counted over all stored traces. With it, every share of the scoring can be calculated again."""
    f = e.facts
    return {
        "steps": [{"of": s.owner, "window": s.window, "seenBy": s.seen_by, "total": s.total, "failed": s.failed, "slow": s.slow, "notReachable": s.unreachable, "p95Ms": s.p95_ms, "examples": list(s.ids)} for s in f.steps],
        "tracePatterns": [{"requests": p.requests, "failed": p.failed, "slow": p.slow, "origins": list(p.origins), "slowBy": list(p.slow_by),
                           "shares": [{"of": x.owner, "badSteps": x.bad_steps, "explained": x.explained, "extraMs": round(x.extra_ms, 3), "notComparedMs": round(x.unknown_ms, 3)} for x in p.shares], "examples": list(p.examples)} for p in f.patterns[:TRACE_PATTERNS]],
        "traceChains": [{"path": list(c.path), "requests": c.requests, "examples": list(c.examples)} for c in f.chains[:TRACE_PATTERNS]],
    }


def build(e: EvidenceSet, incident: dict, result: dict) -> dict:
    out = {
        "engine": ENGINE, "incidentId": incident["id"], "companyId": e.scope.org_id, "settings": SETTINGS, "settingsSha256": SETTINGS_SHA, "scope": scope(e), **summary(e), "requests": requests(e),
        "logPatterns": [{"service": p.service, "window": p.window, "pattern": p.pattern, "count": p.count, "first": _t(p.first), "last": _t(p.last), "example": p.example, "ref": _ref(p.ref)} for p in e.log_patterns[:PATTERNS]],
        **counted(e),
        "leftOut": {k: n for k, n in (("tracePatterns", len(e.facts.patterns) - TRACE_PATTERNS), ("traceChains", len(e.facts.chains) - TRACE_PATTERNS), ("logPatterns", len(e.log_patterns) - PATTERNS), ("gaps", len(e.gaps) - 100), ("unknownMetrics", len(e.unknown_metrics) - 100)) if n > 0}, "result": result,
    }
    return _fit(out)


def _fit(out: dict) -> dict:
    """A company with very many services must not lose its run because the lists are too long. The ends of lists are left out, and how many."""
    for name in SHORTEN:
        while len(snapshots.canonical(out).encode()) > snapshots.MAX_ONE and out[name]:
            keep = len(out[name]) // 2
            out["leftOut"][name] = out["leftOut"].get(name, 0) + len(out[name]) - keep
            out[name] = out[name][:keep]
    if len(snapshots.canonical(out).encode()) > snapshots.MAX_ONE and (a := out["result"].get("analysis")):  # the answer itself, last of all: the strongest problems stay
        out["result"] = {**out["result"], "analysis": (a := {**a})}
        for name, least in (("dependencies", 0), ("problems", 1), ("observed", 20), ("services", 0)):
            while len(snapshots.canonical(out).encode()) > snapshots.MAX_ONE and len(a[name]) > least:
                keep = max(least, len(a[name]) // 2)
                out["leftOut"][name] = out["leftOut"].get(name, 0) + len(a[name]) - keep
                a[name] = a[name][:keep]
    return out
