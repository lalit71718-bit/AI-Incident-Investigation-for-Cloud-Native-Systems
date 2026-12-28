"""Did the trouble end after the execution? Only stored telemetry decides; that a restart worked says nothing about it.

Three windows are compared with the rules of the investigation (intelligence/anomalies.py, settings.py), so "abnormal" means the same as before:
- usual:  the earlier window of the investigation, which gives the normal values
- before: up to 5 minutes until the execution. The trouble must still be there, otherwise its end has nothing to do with the action
- after:  a fixed window that starts 15 seconds after the execution. It is judged as a whole and only when it is over, so nobody can pick a good moment"""
from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from ..intelligence import anomalies, retrieval
from ..intelligence.anomalies import Signals, is_database
from ..intelligence.errors import RunError
from ..intelligence.evidence import EvidenceSet
from ..intelligence.settings import SCORING, TIMELINE, slower

VERSION = "3.0-verify-3"
RECOVERED, PARTLY, NOT, UNKNOWN = "recovered", "partially recovered", "not recovered", "insufficient evidence"
BEFORE = timedelta(minutes=5)
SETTLE = timedelta(seconds=15)       # requests that began while the service was away may still end
ARRIVAL = timedelta(seconds=20)      # so long telemetry may need to get here
RULES = {
    "minimumRequests": TIMELINE["recovery_requests"],  # in the after window, for every service that is judged by its requests
    "improvedTo": 0.5,               # a failure share or extra time of at most half is an improvement, not a recovery
    "silentSeconds": TIMELINE["silent_seconds"],       # telemetry has to reach this close to the end of the after window
    "abnormal": {k: SCORING[k] for k in ("requests", "failures", "error_points", "error_times", "slow_times", "slow_ms", "very_slow_times", "very_slow_ms", "health_readings", "log_lines", "log_times", "cpu_readings", "cpu_times", "cpu_cores", "memory_full", "memory_high", "memory_points", "database_calls")},
}
FELT = ("errors", "latency", "health", "database")   # what users or callers notice. The verdict rests on these first
EXPECTED_LINES = 3  # at this many expected lines, no line at all happens by chance in about 1 of 20 cases
JUDGED = (*FELT, "logs", "cpu", "memory")
WORDS = {"errors": "failed requests", "latency": "response time", "health": "reachability", "database": "database", "logs": "error lines", "cpu": "CPU", "memory": "memory"}
MEANS = {  # what a result says and what it does not say; the first two limits of every check and report
    RECOVERED: ("The telemetry shows that the trouble ended after the action. It does not prove that the action was the reason.", "The window is short: trouble that returns later is not seen here."),
    PARTLY: ("The telemetry shows an improvement after the action, but trouble remains. This is not a complete recovery, and it does not prove that the action was the reason for the improvement.", "The window is short: what happens later is not seen here."),
    NOT: ("The telemetry still shows trouble after the action. That the action itself worked does not change this.", "The window is short: what happens later is not seen here."),
    UNKNOWN: ("The telemetry is not enough to say what happened to the trouble after the action. This result shows neither a recovery nor a failure of the action.", "The window is short: what happens later is not seen here."),
}
_turn = threading.BoundedSemaphore(2)                # protects the memory of this process


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    def public(self) -> dict:
        return {"start": self.start.isoformat(), "end": self.end.isoformat()}


def before_window(incident_start: datetime, executed_at: datetime) -> Window:
    return Window(min(max(incident_start, executed_at - BEFORE), executed_at - timedelta(minutes=1)), executed_at)


def after_window(ended_at: datetime, seconds: int) -> Window:
    return Window(ended_at + SETTLE, ended_at + SETTLE + timedelta(seconds=seconds))


def usual_window(content: dict) -> Window:
    w = content["scope"]["windows"]["earlier"]
    return Window(datetime.fromisoformat(w["start"]), datetime.fromisoformat(w["end"]))


# ---------- reading ----------

def read(org_id: str, environment: str, source: str, w: Window) -> EvidenceSet:
    """Through the reader of the investigations, with all its limits: company, environment and kind of data are in every query."""
    if not _turn.acquire(timeout=10):
        raise RunError(503, "busy", "AEGIS is busy. Please try again in a moment.", retryAfter=10)
    try:
        return retrieval.read(org_id, {"startedAt": w.start, "endedAt": w.end, "environment": environment, "source": source}, retrieval.Control(30))
    finally:
        _turn.release()


def judge(usual: EvidenceSet, now: EvidenceSet) -> tuple[EvidenceSet, Signals]:
    """The incident part of `now`, compared with the incident part of `usual`. The windows around them, which the reader adds, are not used:
    around the execution they would hold the trouble itself and make it look normal."""
    def part(e: EvidenceSet, name: str) -> dict:
        take = lambda rows: tuple(replace(r, window=name) for r in rows if r.window == "incident")
        # "slow" was counted against the windows around, so it is dropped here; the response time itself is compared below
        steps = tuple(replace(s, slow=0) for s in take(e.facts.steps))
        return {"requests": take(e.requests), "latency": take(e.latency), "readings": take(e.readings), "log_patterns": take(e.log_patterns), "coverage": take(e.coverage), "steps": steps}

    a, b = part(usual, "earlier"), part(now, "incident")
    steps = a.pop("steps") + b.pop("steps")
    scope = replace(now.scope, earlier=usual.scope.start, lead=usual.scope.end)
    both = replace(now, scope=scope, facts=replace(now.facts, steps=steps, began=tuple(x for x in now.facts.began if x.what == "failed" and x.at >= now.scope.start)), **{k: a[k] + b[k] for k in a})
    return both, anomalies.find(both)


def figures(both: EvidenceSet, service: str, window: str) -> dict:
    """The measured numbers of one service, from the same source that the rules use: its own counters, else its traces, else its callers."""
    counted = [r for r in both.requests if r.service == service and r.window == window and r.source == "counter"]
    steps = {s.seen_by: s for s in both.facts.steps if s.owner == service and s.window == window}
    timed = next((x.p95_ms for x in both.latency if x.service == service and x.window == window and x.p95_ms is not None), None)
    own = steps.get("own") or steps.get("callers")
    if counted and sum(r.total for r in counted) > 0:
        total, failed, data = sum(r.total for r in counted), sum(r.server_errors for r in counted), "metrics"
    elif own:
        total, failed, data = own.total, own.failed, "traces"
    else:
        total, failed, data = 0, 0, None
    p95 = timed if timed is not None else own.p95_ms if own else None
    logs = sum(p.count for p in both.log_patterns if p.service == service and p.window == window)
    return {"requests": round(total), "failed": round(failed), "failedShare": round(failed / total, 4) if total else None, "p95Ms": round(p95, 1) if p95 is not None else None, "errorLines": logs, "countedFrom": data}


def _database_slow(both: EvidenceSet, name: str) -> bool | None:
    now, usual = figures(both, name, "incident"), figures(both, name, "earlier")
    if now["requests"] < SCORING["requests"] or usual["requests"] < SCORING["requests"]:
        return None
    return slower(now["p95Ms"], usual["p95Ms"])


# ---------- judging ----------

def trouble(both: EvidenceSet, signals: Signals, services: list[str]) -> list[dict]:
    """What is abnormal at these services in the window, in a fixed order."""
    out = []
    for s in services:
        for kind, x in ((k, signals.of(s).get(k)) for k in JUDGED):
            if x:
                out.append({"service": s, "signal": kind, "text": x.text.replace("(before: ", "(in normal times: "), "records": list(x.ids)})
        if is_database(s) and "database" not in signals.of(s) and _database_slow(both, s):
            f, u = figures(both, s, "incident"), figures(both, s, "earlier")
            out.append({"service": s, "signal": "database", "text": f"The slowest 5% of the calls took {f['p95Ms']:g} ms or more (in normal times: {u['p95Ms']:g} ms)", "records": []})
    return out


def still_there(usual: EvidenceSet, now: EvidenceSet, services: list[str]) -> tuple[list[dict], bool]:
    """For the check before an action: the trouble that the last minutes show, and whether there was telemetry at all."""
    both, signals = judge(usual, now)
    return trouble(both, signals, services), any(c.count for c in both.coverage if c.window == "incident" and c.service in services)


def _change(kind: str, before: dict, after: dict, usual: dict) -> bool:
    """Clearly better, although still abnormal."""
    k = RULES["improvedTo"]
    if kind == "errors" or kind == "database" and before["failed"]:
        return bool(before["failedShare"]) and after["failedShare"] is not None and after["failedShare"] <= before["failedShare"] * k
    if kind in ("latency", "database"):
        if None in (before["p95Ms"], after["p95Ms"], usual["p95Ms"]):
            return False
        return after["p95Ms"] - usual["p95Ms"] <= (before["p95Ms"] - usual["p95Ms"]) * k
    return False


def _log_lines(e: EvidenceSet, service: str) -> int:
    return sum(c.count for c in e.coverage if c.window == "incident" and c.signal == "logs" and c.service == service)


def _expected(usual: EvidenceSet, after: EvidenceSet, service: str) -> float:
    """How many log lines the time after the action would have at the rate of normal times. A service that writes only errors is silent when it is well,
    so silence is good news only if hardly any line was to be expected. Otherwise the lines may be missing."""
    length = lambda e: (e.scope.end - e.scope.start).total_seconds()
    return _log_lines(usual, service) * length(after) / max(length(usual), 1)


def compare(content: dict, services: list[str], usual: EvidenceSet, before: EvidenceSet, after: EvidenceSet, windows: dict[str, Window]) -> dict:
    """The whole judgement, from three readings. `services`: the target first, then what it affected."""
    b, b_signals = judge(usual, before)
    a, a_signals = judge(usual, after)
    was = trouble(b, b_signals, services)
    rows, end = [], after.scope.end
    numbers = {s: {"usual": figures(a, s, "earlier"), "before": figures(b, s, "incident"), "after": figures(a, s, "incident")} for s in services}
    now = {(x["service"], x["signal"]): x for x in trouble(a, a_signals, services)}
    for x in was:
        s, kind = x["service"], x["signal"]
        f = numbers[s]
        bad = now.get((s, kind))
        judged = (s, kind) in a_signals.normal and (kind not in ("errors", "latency", "database") or f["after"]["requests"] >= RULES["minimumRequests"])
        silent = not bad and not judged and kind == "logs" and f["after"]["requests"] >= RULES["minimumRequests"] <= f["usual"]["requests"] and not _log_lines(after, s) and _expected(usual, after, s) < EXPECTED_LINES
        judged = judged or silent
        state = ("improved" if _change(kind, f["before"], f["after"], f["usual"]) else "still there") if bad else "gone" if judged else "not measured"
        why = bad["text"] if bad else "No log lines. The service writes hardly any in normal times, and its requests were measured" if silent else "Normal again under the rules of the investigation" if judged else "Not enough telemetry after the action to judge this"
        rows.append({"service": s, "signal": kind, "label": WORDS[kind], "before": x["text"], "after": why, "state": state, "records": {"before": x["records"], "after": bad["records"] if bad else []}})
    known = {(x["service"], x["signal"]) for x in was}
    others = [x for x in trouble(a, a_signals, sorted({*services, *a_signals.abnormal}))]
    before_all = {(x["service"], x["signal"]) for x in trouble(b, b_signals, sorted({*services, *b_signals.abnormal}))}
    new = [x for x in others if (x["service"], x["signal"]) not in known | before_all and x["signal"] in FELT]
    quiet = []
    for s in services:
        if is_database(s):
            continue
        last = max((c.last for c in a.coverage if c.window == "incident" and c.service == s and c.last), default=None)
        if last is None or (end - last).total_seconds() > RULES["silentSeconds"]:
            quiet.append({"service": s, "lastRecord": last.isoformat() if last else None})
    verdict, reason = _verdict(rows, new, quiet, services, numbers)
    return {
        "version": VERSION, "verdict": verdict, "reason": reason, "windows": {k: w.public() for k, w in windows.items()}, "services": services, "signals": rows, "newTrouble": new, "silent": quiet,
        "measured": [{"service": s, **v} for s, v in numbers.items()], "rules": RULES, "recordsRead": {k: sum(c.count for c in e.coverage if c.window == "incident") for k, e in (("usual", usual), ("before", before), ("after", after))},
        "limits": [*MEANS[verdict]] + ([f"Part of the usual values is no longer stored ({', '.join(usual.expired)})."] if usual.expired else []),
    }


def _share(x: dict) -> float:
    return x["failedShare"] or 0.0


def _verdict(rows: list[dict], new: list[dict], quiet: list[dict], services: list[str], numbers: dict) -> tuple[str, str]:
    names = lambda xs: ", ".join(f"{x['service']} ({x['label']})" for x in xs)
    if not rows:
        return UNKNOWN, "The last minutes before the action did not show the trouble any more, or had no telemetry. So nothing can be said about what the action changed."
    felt = [r for r in rows if r["signal"] in FELT] or rows
    by = lambda state, xs=rows: [r for r in xs if r["state"] == state]
    still, better, missing = by("still there"), by("improved"), by("not measured")
    silent = {q["service"] for q in quiet}
    # Failing answers can be fast, and a service that answers again can still fail. So as long as its requests fail as before, or fail now and did not before,
    # nothing else at this service counts as better. A service that fell silent did not show that it is better either.
    failing = {r["service"] for r in rows if r["signal"] == "errors" and r["state"] in ("still there", "not measured")} | {x["service"] for x in new if x["signal"] == "errors"}
    helped = [r for r in by("gone", felt) + by("improved", felt) if r["service"] not in silent and (r["signal"] == "errors" or r["service"] not in failing)]
    # Worse: a larger share of the requests fails than before, and it was judged on enough requests. Then no other improvement makes it a partial recovery.
    more = lambda s: _share(numbers[s]["after"]) > _share(numbers[s]["before"])
    errors = [r for r in by("still there", felt) if r["signal"] == "errors" or r["signal"] == "database" and numbers[r["service"]]["before"]["failed"]]
    fresh = [x for x in new if x["signal"] == "errors" and x["service"] in services]
    worse = [x for x in errors + fresh if more(x["service"])]
    # Too few requests for a judgement, but some of them failed: not judged as failing, but not as well either.
    few = [s for s in services if numbers[s]["after"]["failed"] and numbers[s]["after"]["requests"] < RULES["minimumRequests"]]
    count = lambda ss: "; ".join(f"{s}: {n['after']['failed']} of {n['after']['requests']} requests failed after the action, {n['before']['failed']} of {n['before']['requests']} before" for s in dict.fromkeys(ss) for n in (numbers[s],))
    # Only the figures, never a word like "larger": one request at the edge of a window can turn the comparison around.
    share = lambda x: f"{x['failed']} of {x['requests']}" + (f" ({round(100 * x['failed'] / x['requests'], 1):g}%)" if x["requests"] else "")
    figures = "; ".join(f"{s}: {share(numbers[s]['before'])} before the action, {share(numbers[s]['after'])} after" for s in dict.fromkeys(x["service"] for x in errors + fresh))
    bad = by("still there", felt)
    if worse or (bad or fresh) and not helped:
        text = (f"The trouble is still there: {names(bad)}. " if bad else f"New trouble: {', '.join(x['service'] + ': ' + x['text'] for x in fresh)}. ") + (f"Failed requests: {figures}." if figures else "")
        return NOT, text.strip()
    if missing or quiet or few:
        if helped and (still or better or new):
            return PARTLY, f"Better, but not over: {names(still + better) or ', '.join(x['service'] for x in new)}. Not everything could be measured."
        return UNKNOWN, " ".join(x for x in (
            "Missing telemetry is not a recovery.", f"Not enough data after the action for: {names(missing)}." if missing else "", f"No telemetry up to the end of the window from: {', '.join(q['service'] for q in quiet)}." if quiet else "",
            f"Still abnormal: {names(still + better)}." if still or better else "", f"New trouble: {', '.join(x['service'] for x in new)}." if new else "", f"Too few requests to judge, but some failed: {count(few)}." if few else "") if x)
    if still or better:
        return PARTLY, f"Part of the trouble is over or less, but trouble remains: {names(still + better)}."
    if new:
        return PARTLY, f"The earlier trouble is over, but there is new trouble: {', '.join(x['service'] + ': ' + x['text'] for x in new[:3])}."
    text = count(services[:1]) if numbers[services[0]]["after"]["requests"] else names(rows)
    return RECOVERED, f"All {len(rows)} abnormal signals are normal again over the whole window. {text}."
