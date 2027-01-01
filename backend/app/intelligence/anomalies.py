"""Which signals are abnormal? Fixed rules, always with a minimum amount and a minimum change (settings.py). Nothing here names a cause.

Every abnormal signal is reported by itself, also when it is the only one. What could not be judged is said, never taken as normal."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from .evidence import EvidenceSet, Reading, Steps
from .settings import SCORING as S, slower

KINDS = ("errors", "latency", "logs", "cpu", "memory", "health", "database")
OUT_OF_MEMORY = re.compile(r"out of memory|oom.?kill|outofmemoryerror|cannot allocate memory", re.I)
CRASH = re.compile(r"\bpanic:|segmentation fault|sigsegv|fatal error|crashloopbackoff|core dumped", re.I)
EXAMPLES = 5


@dataclass(frozen=True, slots=True)
class Signal:
    service: str
    kind: str                 # one of KINDS, or crash
    data: str                 # metrics, logs or traces
    text: str
    fault: bool               # a record says it directly; otherwise a value that is clearly different from before
    began: datetime | None
    within_s: float           # how exactly the beginning is known
    ids: tuple[int, ...]      # a few of the records
    records: int
    already: bool = False     # the earlier window shows it too
    compared: bool = True     # there was an earlier value to compare with
    exhausted: str | None = None  # what is used up


@dataclass(frozen=True)
class Signals:
    abnormal: dict[str, dict[str, Signal]]  # service or database -> kind -> signal
    normal: frozenset[tuple[str, str]]      # judged, and nothing abnormal
    requests: dict[str, float]              # requests or calls of the incident window
    every: dict[str, float]                 # seconds between two readings
    unchanged: tuple[str, ...]              # failures as often as before: not abnormal, but not healthy either
    compared: frozenset[str]                # services with a usable earlier window

    def of(self, service: str) -> dict[str, Signal]:
        return self.abnormal.get(service, {})

    def kinds(self, service: str) -> list[str]:
        return [k for k in KINDS if k in self.of(service)]


def is_database(owner: str) -> bool:
    return owner.startswith("db:")


def number(v: float) -> str:
    return f"{v:,.0f}" if v >= 100 or v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")


def percent(share: float) -> str:
    return f"{share * 100:.0f}%" if share >= 0.1 or share == 0 else f"{share * 100:.1f}%"


def clock(t: datetime | None) -> str:
    return f"{t:%H:%M:%S} UTC" if t else "an unknown time"


def cpu_high(v: float, usual: float) -> bool:
    return v >= usual * S["cpu_times"] and v >= usual + S["cpu_cores"]


def memory_high(v: float, usual: float | None) -> bool:
    return v >= S["memory_full"] or usual is not None and v >= S["memory_high"] and v >= usual + S["memory_points"]


def find(e: EvidenceSet) -> Signals:
    b = _Finder(e)
    for look in (b.requests, b.response_times, b.logs, b.cpu, b.memory, b.health, b.connections):
        look()
    return Signals({k: dict(v) for k, v in sorted(b.abnormal.items())}, frozenset(b.normal), dict(b.counted), b.every, tuple(b.unchanged), frozenset(b.compared))


class _Finder:
    def __init__(self, e: EvidenceSet):
        self.e, self.abnormal, self.normal = e, defaultdict(dict), set()
        self.counted: dict[str, float] = {}
        self.unchanged: list[str] = []
        self.compared: set[str] = set()
        self.began = {(b.owner, b.what): b.at for b in e.facts.began}
        self.steps: dict[tuple[str, str, str], Steps] = {(s.owner, s.window, s.seen_by): s for s in e.facts.steps}
        self.readings: dict = defaultdict(lambda: defaultdict(list))
        for r in e.readings:
            self.readings[r.measure, r.service][r.labels].append(r)
        self.every = {}
        for (_, service), series in self.readings.items():
            gaps = [(b.at - a.at).total_seconds() for g in series.values() for a, b in zip(g, g[1:]) if b.at > a.at]
            if gaps:
                self.every[service] = max(self.every.get(service, 0), median(gaps))

    def judge(self, s: Signal | None, service: str, kind: str) -> None:
        if s is None:
            self.normal.add((service, kind))
        elif kind not in self.abnormal[service]:
            self.abnormal[service][kind] = s

    # ---------- failed requests ----------
    def requests(self) -> None:
        counted: dict = defaultdict(lambda: [0.0, 0.0, (), 0, None])  # requests, failures, ids, records, first minute with a failure
        for r in self.e.requests:
            if r.source == "counter":
                c = counted[r.service, r.window]
                c[0], c[1], c[3] = c[0] + r.total, c[1] + r.server_errors, c[3] + r.ref.count
                if r.server_errors:
                    c[2], c[4] = (c[2] + r.ref.ids)[:EXAMPLES], c[4] or r.minute
        owners = {s.owner for s in self.e.facts.steps} | {service for service, _ in counted}
        for o in sorted(owners):
            own, calls = self.steps.get((o, "incident", "own")), self.steps.get((o, "incident", "callers"))
            own0, calls0 = self.steps.get((o, "earlier", "own")), self.steps.get((o, "earlier", "callers"))
            before = [sum(x) for x in zip(*((s.total, s.failed) for s in (own0, calls0) if s))] or [0, 0]
            now, usual = counted.get((o, "incident")), counted.get((o, "earlier"))
            found = []
            if now and now[0] >= S["requests"]:
                n0, bad0 = (usual[0], usual[1]) if usual else (0, 0)
                found.append(self.failures(o, now[0], now[1], n0, bad0, "metrics", "requests", now[2], now[3], now[4]))
            elif own and own.total >= S["requests"]:
                found.append(self.failures(o, own.total, own.failed, before[0], before[1], "traces", "stored requests", own.ids, own.total))
            if calls and calls.total >= S["requests"]:
                found.append(self.failures(o, calls.total, calls.failed, before[0], before[1], "traces", "database calls" if is_database(o) else "calls recorded by its callers", calls.ids, calls.total, unreachable=calls.unreachable, slow=calls.slow))
            self.counted[o] = max(now[0] if now else 0, own.total if own else 0, calls.total if calls else 0)
            if max(usual[0] if usual else 0, before[0]) >= S["requests"]:
                self.compared.add(o)
            if found:
                self.judge(next((f for f in found if f), None), o, "database" if is_database(o) else "errors")

    def failures(self, o, n, bad, n0, bad0, data, what, ids, records, minute=None, unreachable=0, slow=0) -> Signal | None:
        share, usual = bad / n, bad0 / n0 if n0 >= S["requests"] else None
        at = self.began.get((o, "failed"))
        began, within = (at, 0.0) if at else (minute, 60.0)
        compared = f" (before: {percent(usual)})" if usual is not None else " (nothing earlier to compare with)"
        if bad >= S["failures"] and share - (usual or 0) >= S["error_points"] and share >= S["error_times"] * (usual or 0):
            text = f"{number(bad)} of {number(n)} {what} failed{compared}" + (", because it was not reachable" if unreachable >= S["database_calls"] else "")
            return Signal(o, "database" if is_database(o) else "errors", data, text, True, began, within, tuple(ids[:EXAMPLES]), records, already=bad0 >= S["failures"] and (usual or 0) >= S["error_points"], compared=usual is not None)
        if is_database(o) and slow >= S["database_calls"]:
            now, before = self.steps[o, "incident", "callers"], self.steps[o, "earlier", "callers"]  # slow is only known in comparison with earlier
            text = f"{number(slow)} of {number(n)} database calls were much slower than before (the slowest 5% took {number(now.p95_ms)} ms or more, before: {number(before.p95_ms)} ms)"
            return Signal(o, "database", data, text, False, self.began.get((o, "slow")), 0.0, tuple(ids[:EXAMPLES]), records)
        if bad >= S["failures"] and share >= S["error_points"]:
            self.unchanged.append(f"{o}: {number(bad)} of {number(n)} {what} failed, about as often as before ({percent(usual or 0)})")
        return None

    # ---------- response time ----------
    def response_times(self) -> None:
        measured = {(x.service, x.window): x for x in self.e.latency}
        for o in sorted({s for s, _ in measured} | {s.owner for s in self.e.facts.steps if not is_database(s.owner)}):
            found, judged = None, False
            pairs = [("metrics", measured.get((o, "incident")), measured.get((o, "earlier")))] + [("traces", self.steps.get((o, "incident", by)), self.steps.get((o, "earlier", by))) for by in ("own", "callers")]
            for data, now, before in pairs:
                if not now or not before or now.total < S["requests"] or before.total < S["requests"] or now.p95_ms is None or before.p95_ms is None:
                    continue
                judged = True
                if slower(now.p95_ms, before.p95_ms):
                    at, ids = self.began.get((o, "slow")), now.ids if data == "traces" else tuple(i for r in self.e.requests if r.service == o and r.window == "incident" and r.source == "histogram" for i in r.ref.ids)[:EXAMPLES]
                    minute = None if at else next((r.minute for r in self.e.requests if r.service == o and r.source in ("histogram", "span") and r.window != "earlier" and slower(r.p95_ms, before.p95_ms)), None)
                    found = Signal(o, "latency", data, f"The slowest 5% of the requests took {number(now.p95_ms)} ms or more (before: {number(before.p95_ms)} ms)", False, at or minute, 0.0 if at else 60.0, tuple(ids[:EXAMPLES]), round(now.total))
                    break
            if judged:
                self.judge(found, o, "latency")

    # ---------- logs ----------
    def logs(self) -> None:
        s = self.e.scope
        scale = (s.end - s.start) / (s.lead - s.earlier)
        per: dict = defaultdict(dict)
        for p in self.e.log_patterns:
            per[p.service, p.pattern][p.window] = p
        sent = {c.service for c in self.e.coverage if c.signal == "logs" and c.window == "incident" and c.count}
        best: dict = {}
        for (service, _), w in sorted(per.items()):
            if not (now := w.get("incident")):
                continue
            before = w["earlier"].count if "earlier" in w else 0
            starts = [x.began for name, x in w.items() if x.began and (name == "incident" or name == "lead" and x.count >= S["log_lines"])]
            began = min(starts, default=None)
            if not before and (memory := bool(OUT_OF_MEMORY.search(now.example))) | bool(CRASH.search(now.example)):
                self.judge(Signal(service, "crash", "logs", f"{'Out of memory' if memory else 'Crash'} in the log: \"{now.example[:160]}\"", True, began, 0.0, now.ref.ids[:EXAMPLES], now.ref.count, exhausted="memory" if memory else None), service, "crash")
            if now.count >= S["log_lines"] and now.count >= S["log_times"] * before * scale:
                x = Signal(service, "logs", "logs", f"{now.count} error lines like \"{now.example[:160]}\" (before: {before})", now.critical > 0, began, 0.0, now.ref.ids[:EXAMPLES], now.ref.count, already=before >= S["log_lines"])
                rank = (now.critical > 0, now.count)
                if service not in best or rank > best[service][0]:
                    best[service] = rank, x
        for service in sorted(sent):
            self.judge(best[service][1] if service in best else None, service, "logs")

    # ---------- readings ----------
    def series(self, measure: str):
        for (m, service), series in sorted(self.readings.items()):
            if m == measure:
                earlier = [r.value for g in series.values() for r in g if r.window == "earlier"]
                for labels, g in sorted(series.items()):
                    mine = [r.value for r in g if r.window == "earlier"] or earlier
                    yield service, [r for r in g if r.window != "earlier"], median(mine) if mine else None, g

    def streak(self, now: list[Reading], bad, length: int, of: int) -> list[Reading] | None:
        """The first `of` readings in a row with at least `length` bad ones, of which one lies in the incident window."""
        for i in range(max(0, len(now) - of + 1)):
            part = [r for r in now[i:i + of] if bad(r.value)]
            if len(part) >= length and part[-1].window == "incident":
                while i and bad(now[i - 1].value):
                    i -= 1
                    part.insert(0, now[i])
                return part
        return None

    def judged(self, service, kind, now, make, need) -> None:
        if sum(r.window == "incident" for r in now) >= need:
            self.judge(make, service, kind)

    def cpu(self) -> None:
        for service, now, usual, _ in self.series("cpu"):
            part = usual is not None and self.streak(now, lambda v: cpu_high(v, usual), S["cpu_readings"], S["cpu_readings"])
            top = max((r.value for r in now), default=0)
            x = Signal(service, "cpu", "metrics", f"CPU rose from {number(usual)} to {number(top)} cores at {clock(part[0].at)}", False, part[0].at - timedelta(seconds=self.every.get(service, 0)) if part[0].own_time else None, self.every.get(service, 0), part[0].ids[-1:] + tuple(r.ids[-1] for r in part[1:EXAMPLES]), len(part), exhausted="CPU") if part else None
            if usual is not None:
                self.judged(service, "cpu", now, x, S["cpu_readings"])

    def memory(self) -> None:
        for service, now, usual, _ in self.series("memory"):
            part = self.streak(now, lambda v: memory_high(v, usual), 2, 3) or self.streak(now, lambda v: v >= S["memory_full"], 2, 2)
            x = None
            if part:
                x = Signal(service, "memory", "metrics", f"Memory reached {percent(max(r.value for r in now))} of the limit" + (f" (before: {percent(usual)})" if usual is not None else " (nothing earlier to compare with)"), False, part[0].at if part[0].own_time else None,
                           self.every.get(service, 0), tuple(r.ids[0] for r in part[:EXAMPLES]), len(part), already=(usual or 0) >= S["memory_high"], compared=usual is not None, exhausted="memory")
            self.judged(service, "memory", now, x, 2)

    def health(self) -> None:
        for service, now, _, g in self.series("health"):
            need = S["health_readings"]
            part = self.streak(now, lambda v: v == 0, need, need)
            x = None
            if part:
                back = next((r.at for r in now if r.at > part[-1].at and r.value), None)
                zeros = [r for r in now if r.value == 0]
                text = f"Not reachable from {clock(part[0].at)}" + (f" to {clock(back)}" if back and not any(r.at > back for r in zeros) else ", with interruptions" if back else " to the end of the window")
                before = [r.value for r in g if r.window == "earlier"]
                x = Signal(service, "health", "metrics", text, True, part[0].at if part[0].own_time else None, self.every.get(service, 0), tuple(r.ids[0] for r in part[:EXAMPLES]), len(zeros), already=before.count(0) >= need)
            self.judged(service, "health", now, x, need)

    def connections(self) -> None:
        for (measure, service), series in sorted(self.readings.items()):
            if measure != "connections":
                continue
            by: dict = defaultdict(dict)
            for labels, g in series.items():
                state = next((v.lower() for k, v in labels if k.split(".")[-1] == "state" or k.endswith("_state")), "")
                rest = tuple(kv for kv in labels if not (kv[0].split(".")[-1] == "state" or kv[0].endswith("_state")))
                for r in g:
                    if r.window != "earlier":
                        by[rest, r.at][state] = r
            pairs: dict = defaultdict(list)
            for (rest, at), x in sorted(by.items(), key=lambda kv: kv[0][1]):
                if "used" in x and "max" in x and x["max"].value > 0:
                    pairs[rest].append((x["used"], x["max"]))
            found, enough = None, False
            for g in pairs.values():
                enough = enough or sum(u.window == "incident" for u, _ in g) >= 2
                for a, b in zip(g, g[1:]):
                    if b[0].window == "incident" and all(u.value >= S["connections_used"] * m.value for u, m in (a, b)):
                        found = Signal(service, "database", "metrics", f"{number(b[0].value)} of {number(b[1].value)} database connections in use at {clock(b[0].at)}", False, a[0].at if a[0].own_time else None, self.every.get(service, 0), (*a[0].ids, *b[0].ids), 2, exhausted="database connections")
                        break
            if enough:
                self.judge(found, service, "database")
