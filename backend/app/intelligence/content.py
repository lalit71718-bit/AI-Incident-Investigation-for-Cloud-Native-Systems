"""The text of a snapshot: scope, windows, settings, evidence and result of one run. Plain calculations on an EvidenceSet.

Only listed fields are copied, never a raw record or a stack trace. Texts were redacted when they arrived and again when they were read."""
from __future__ import annotations

import hashlib
import json

from . import retrieval, settings, snapshots
from .citations import FORMULAS, MAX_ORIGINALS, Book, cited, problems
from .evidence import EvidenceSet

ENGINE = settings.ENGINE
PATTERNS, TRACE_PATTERNS = 50, 200  # the most frequent ones; the number left out is written down
SHORTEN = ("logPatterns", "requests", "gaps", "unknownMetrics", "openedTraces", "readings", "coverage", "calls", "tracePatterns", "traceChains", "steps", "points", "evidence", "services")  # in this order, when a snapshot would be too large

SETTINGS = {  # everything that decides what is read; saved with its checksum in every snapshot
    "querySeconds": retrieval.QUERY_S, "readSeconds": retrieval.READ_S, "maxServices": retrieval.MAX_SERVICES, "openedTraces": retrieval.OPENED, "maxSpansPerTrace": retrieval.MAX_SPANS, "maxOpenedSpans": retrieval.MAX_OPENED_SPANS,
    "maxLogLines": retrieval.MAX_LINES, "maxLogPatterns": retrieval.MAX_PATTERNS, "maxMetricPoints": retrieval.MAX_POINTS, "maxSeries": retrieval.MAX_SERIES, "maxRows": retrieval.MAX_ROWS, "savedPatterns": PATTERNS, "metrics": retrieval.METRICS,
    "scoring": settings.SCORING, "timeline": settings.TIMELINE, "maxOriginals": MAX_ORIGINALS, "maxReleases": retrieval.MAX_RELEASES,
}
SETTINGS_SHA = hashlib.sha256(json.dumps(SETTINGS, sort_keys=True).encode()).hexdigest()


def _t(x) -> str | None:
    return x.isoformat() if x else None


def scope(e: EvidenceSet) -> dict:
    s = e.scope
    return {"environment": s.environment, "source": s.data_class, "readAt": _t(s.read_at), "windows": {n: {"start": _t(a), "end": _t(b)} for n, a, b in s.windows()}, "openEnd": s.open, "preliminary": s.preliminary,
            "records": e.records, "recentRecords": e.recent}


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


def build(e: EvidenceSet, incident: dict, investigation_id: str, result: dict, book: Book, originals: list[dict]) -> dict:
    """Raises when a statement of the result does not lead to an item of this snapshot."""
    t = {k: v for k, v in summary(e).items() if k not in ("coverage", "traces", "gaps")} | book.tables
    out = {
        "engine": ENGINE, "investigationId": investigation_id, "incidentId": incident["id"], "companyId": e.scope.org_id, "settings": SETTINGS, "settingsSha256": SETTINGS_SHA, "scoringSha256": settings.SCORING_SHA, "scope": scope(e), **t,
        "formulas": {letter: f"{name}: {text}" for name, (letter, text) in FORMULAS.items()} | {"R": "evidence: one stored record. sha256: checksum of what was received", "T": "evidence: one stored trace",
                                                                                                     "V": "releases: the pipeline said that a new version of a service is live. AEGIS did not measure this, and the points do not use it"},
        "releases": [{"id": f"V{n}", "recordId": r.record, "service": r.service, "window": r.window, "at": _t(r.at), "version": r.version, "previousVersion": r.previous, "commit": r.commit, "previousCommit": r.previous_commit, "title": r.title,
                      "files": r.files, "diff": r.diff, "takesBack": r.takes_back} for n, r in enumerate(e.releases, 1)],
        "evidence": originals, "leftOut": {}, "result": result,
    }
    if book.not_taken > 0:
        out["leftOut"]["evidence"] = book.not_taken
    out = _fit(out)
    if wrong := problems(out):
        raise RuntimeError(f"{len(wrong)} statements without saved evidence")
    return out


def _drop(out: dict, name: str, keep: int, needed: set[str]) -> None:
    """Items that a statement names always stay; of the others the first ones, up to `keep` in all."""
    rows = out[name]
    named = sum(isinstance(r, dict) and r.get("id") in needed for r in rows)
    free, stay = max(0, keep - named), []
    for r in rows:
        if isinstance(r, dict) and r.get("id") in needed:
            stay.append(r)
        elif free:
            stay.append(r)
            free -= 1
    if len(stay) < len(rows):
        out["leftOut"][name] = out["leftOut"].get(name, 0) + len(rows) - len(stay)
        out[name] = stay


def _fit(out: dict) -> dict:
    """A company with very many services must not lose its run because the lists are too long. What no statement names is left out first, and how much is written down."""
    large = lambda: len(snapshots.canonical(out).encode()) > snapshots.MAX_ONE
    needed = cited(out["result"])
    for name, n in (("logPatterns", PATTERNS), ("tracePatterns", TRACE_PATTERNS), ("traceChains", TRACE_PATTERNS), ("calls", TRACE_PATTERNS)):
        _drop(out, name, n, needed)

    def lists() -> None:
        for name in SHORTEN:
            keep = len(out[name])
            while keep and large():
                keep //= 2
                _drop(out, name, keep, needed)

    lists()
    if large() and (a := out["result"].get("analysis")):  # then the answer itself, last of all: the observations and the problems go last
        line = {**a["timeline"], "recovery": {**a["timeline"]["recovery"]}}
        out["result"] = {**out["result"], "analysis": (a := {**a, "timeline": line})}
        for part, name, least, said in ((line, "events", 20, "events"), (line["recovery"], "services", 20, "recoveryOfServices"), (a, "services", 0, "statusOfServices"), (a, "dependencies", 0, "dependencies"), (line, "notKnown", 5, "notKnown"), (a, "impact", 20, "impact"), (a, "observed", 20, "observed"), (a, "problems", 1, "problems")):
            while large() and len(part[name]) > least:
                keep = max(least, len(part[name]) // 2)
                out["leftOut"][said] = out["leftOut"].get(said, 0) + len(part[name]) - keep
                part[name] = part[name][:keep]
                needed = cited(out["result"])
                lists()
    return out
