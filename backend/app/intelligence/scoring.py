"""Which cause fits the evidence best? The formula of section 4 of the design, with the numbers of settings.py. Plain calculations: the same
evidence always gives the same result, and every point can be recalculated by hand from what is returned here.

A cause is a hypothesis. It is only named when all conditions are met; otherwise the missing condition is returned instead."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from .anomalies import KINDS, Signals, clock, is_database, number, percent
from .dependencies import DIRECT, INDIRECT, NO_FAULT as NO_FAULT_SEEN, NOT_KNOWN, SEPARATE, Graph, enough, impact
from .evidence import EvidenceSet, TracePattern
from .settings import SCORING as S

SUSPECTED, INSUFFICIENT, NO_FAULT = "suspected cause", "insufficient evidence", "no fault found"
MAX_PROBLEMS, MAX_CANDIDATES, MAX_TOLD = 10, 10, 30  # what is listed; everything is calculated
NOT_A_CHANCE = "This shows how well the evidence fits. It is not the chance of being right."
HIGH, MEDIUM, LOW = 3, 2, 1
WORDS = {HIGH: "high", MEDIUM: "medium", LOW: "low"}
FAULT_KINDS = {"errors": "fails", "slow": "is slow", "not reachable": "is not reachable", "cpu": "needs too much CPU", "memory": "runs out of memory"}


@dataclass
class Candidate:
    service: str
    points: dict[str, float] = field(default_factory=dict)      # O F K T C E N L, the last three negative
    supports: list[dict] = field(default_factory=list)
    opposes: list[dict] = field(default_factory=list)
    unjudged: list[dict] = field(default_factory=list)
    origin_failed: float = 0.0
    origin_slow: float = 0.0
    seen: int = 0
    bad: int = 0        # its failed or slow steps, and how many of them a service below explains
    explained: int = 0

    @property
    def raw(self) -> float:
        return sum(self.points.values())

    @property
    def score(self) -> float:
        return min(100.0, max(0.0, self.raw))

    @property
    def origin(self) -> float:
        return max(self.origin_failed, self.origin_slow)


@dataclass
class Problem:
    roots: tuple[str, ...]
    failed: list[TracePattern]
    slow: list[TracePattern]
    all: list[TracePattern]
    traced: bool = True
    candidates: list[Candidate] = field(default_factory=list)

    @property
    def requests(self) -> int:
        return sum(p.requests for p in self.all)


# ---------- which requests belong together ----------
def problems(e: EvidenceSet, graph: Graph) -> list[Problem]:
    """Two origins belong to one problem when the trouble of one lies inside the trouble of the other, or when they usually fail in the same requests.
    A service above several problems, like a common entry service, belongs to the one it shares most with. It never joins them: they would be the same two faults without it."""
    count: dict = defaultdict(int)
    together: dict = defaultdict(int)
    for p in e.facts.patterns:
        for o in {*p.origins, *p.slow_by}:
            count[o] += p.requests
        for owners in (p.origins, p.slow_by):
            for a in owners:
                for b in owners:
                    if a < b:
                        together[a, b] += p.requests
    boss = {o: o for o in count}

    def top(o):
        while boss[o] != o:
            o = boss[o]
        return o

    def join(a, b):
        a, b = sorted((top(a), top(b)))
        boss[b] = a

    links: dict = defaultdict(dict)  # service -> services below it that it belongs together with, and in how many requests
    for (a, b), n in sorted(together.items()):
        if n >= S["group_requests"] and n >= S["group_overlap"] * min(count[a], count[b]):
            up, down = graph.shared(b, a), graph.shared(a, b)
            if up == down:  # side by side
                join(a, b)
            else:
                high, low = (a, b) if up > down else (b, a)
                links[high][low] = n
    for low in sorted(count):
        for high in sorted(count):
            n = graph.shared(low, high) if low != high else 0
            if n >= S["group_requests"] and n >= S["group_explained"] * count[high]:
                links[high][low] = max(n, links[high].get(low, 0))
    for high in sorted(links, key=lambda o: (sum(graph.shared(x, o) > 0 for x in count), o)):  # from below to above
        shared: dict = defaultdict(int)
        for low, n in links[high].items():
            shared[top(low)] = max(shared[top(low)], n)
        join(high, min(shared, key=lambda g: (-shared[g], g)))
    groups: dict = defaultdict(set)
    for o in count:
        groups[top(o)].add(o)
    out = []
    for g in groups.values():
        failed, slow = [p for p in e.facts.patterns if g & set(p.origins)], [p for p in e.facts.patterns if g & set(p.slow_by)]
        out.append(Problem(tuple(sorted(g)), failed, slow, [p for p in e.facts.patterns if g & {*p.origins, *p.slow_by}]))
    return sorted(out, key=lambda p: (-p.requests, p.roots))


# ---------- the points of one candidate ----------
class _Scorer:
    def __init__(self, e: EvidenceSet, sig: Signals, graph: Graph):
        self.e, self.sig, self.graph = e, sig, graph
        self.have = {(c.service, c.signal): c.count for c in e.coverage if c.window == "incident"}
        self.steps = {(s.owner, s.seen_by): s for s in e.facts.steps if s.window == "incident"}

    def near(self, *services: str) -> float:
        return max([S["same_time_s"], *(self.sig.every.get(s, 0) for s in services), *(x.within_s for s in services for x in self.sig.of(s).values())])

    def began(self, service: str):
        return min((x.began for x in self.sig.of(service).values() if x.began), default=None)

    def unreachable(self, o: str) -> bool:
        calls = self.steps.get((o, "callers"))
        return "health" in self.sig.of(o) or bool(calls and calls.unreachable >= S["database_calls"])

    def own_fault(self, o: str) -> tuple[int, str]:
        mine = self.sig.of(o)
        if self.unreachable(o):
            calls = self.steps.get((o, "callers"))
            return S["not_reachable"], mine["health"].text if "health" in mine else f"Its callers could not reach it in {number(calls.unreachable)} calls"
        if x := next((x for x in mine.values() if x.exhausted), None):
            return S["exhausted"], x.text
        if is_database(o) and "database" in mine:
            return S["exhausted"], mine["database"].text
        if x := next((x for k, x in mine.items() if k == "crash" or k == "logs" and x.fault), None):
            return S["crash"], x.text
        return 0, ""

    def score(self, o: str, p: Problem, others: list[str]) -> Candidate:
        c, mine = Candidate(o), self.sig.of(o)

        def add(part: str, points: float, text: str, signals: tuple[str, ...] = (), traces=()):
            c.points[part] = points
            if points:
                (c.supports if points > 0 else c.opposes).append({"part": part, "points": round(points, 1), "text": text, "signals": list(signals), "traces": list(traces)[:5]})

        def cannot(part: str, up_to: float, why: str):
            c.unjudged.append({"part": part, "upTo": up_to, "why": why})

        shares = [(q, x) for q in p.all for x in q.shares if x.owner == o]
        with_o = [q for q in p.all if o in q.owners]
        c.seen = sum(q.requests for q in with_o)
        # O and C and E: from all stored traces
        if p.traced:
            failed = sum(q.requests for q in p.failed)
            if failed >= S["failures"]:
                c.origin_failed = sum(q.requests / len(q.origins) for q in p.failed if o in q.origins) / failed
            extra = sum(x.extra_ms for q in p.slow for x in q.shares)
            if extra:
                c.origin_slow = sum(x.extra_ms for q in p.slow for x in q.shares if x.owner == o) / extra
            if c.origin_failed >= c.origin_slow:
                text, there = f"{percent(c.origin_failed)} of {number(failed)} failed requests start to fail here", [q for q in p.failed if o in q.origins]
            else:
                text, there = f"{percent(c.origin_slow)} of the extra time of {number(sum(q.requests for q in p.slow))} slow requests is spent here", [q for q in p.slow if o in q.slow_by]
            add("O", S["origin"] * c.origin, text, traces=[t for q in there for t in q.examples])
            if any(x.unknown_ms for q in p.slow for x in q.shares if x.owner == o):
                cannot("O", round(S["origin"] * (1 - c.origin), 1), "part of its time could not be compared, because these steps did not happen earlier")
        else:
            cannot("O", S["origin"], "no stored trace shows where the requests start to fail")
        points, text = self.own_fault(o)
        add("F", points, text, tuple(k for k, x in mine.items() if x.text == text))
        kinds = self.sig.kinds(o)
        add("K", min(S["kinds"], S["kind"] * len(kinds)), f"{len(kinds)} kind(s) of abnormal signal: {', '.join(kinds)}", tuple(kinds))
        for signal, part in (("logs", ("logs",)), ("metrics", ("cpu", "memory", "health"))):
            if not is_database(o) and not self.have.get((o, signal)):
                cannot("K", S["kind"] * len(part), f"it sent no {signal} in the incident window")
                if points < S["not_reachable"]:
                    cannot("F", S["crash"] if signal == "logs" else S["not_reachable"], f"without {signal}, a fault of its own may stay unseen")
        # T: who was first?
        at, rest = self.began(o), [(self.began(x), x) for x in others if x != o and self.sig.of(x)]
        known = [(t, x) for t, x in rest if t]
        if mine and at is None:
            cannot("T", S["first"], "its records have no usable time of their own")
        elif mine and len(known) < len(rest):
            cannot("T", S["first"], "other services sent records without a usable time")
        elif mine:
            gap = lambda t, x: (at - t) <= timedelta(seconds=self.near(o, x))
            if all(t - at > timedelta(seconds=self.near(o, x)) for t, x in known):
                add("T", S["first"], f"Its signals began first, at {clock(at)}" if known else f"No other service of this problem shows an abnormal signal (first one here at {clock(at)})", tuple(k for k, x in mine.items() if x.began == at))
            elif all(gap(t, x) for t, x in known):
                add("T", S["same_time"], f"Its signals began at {clock(at)}, at the same time as others", tuple(k for k, x in mine.items() if x.began == at))
        c.points.setdefault("T", 0)
        if p.traced and p.requests:
            add("C", S["coverage"] * c.seen / p.requests, f"{number(c.seen)} of {number(p.requests)} failed or slow requests pass through it", traces=[t for q in with_o for t in q.examples])
            bad, explained = sum(x.bad_steps for _, x in shares), sum(x.explained for _, x in shares)
            c.bad, c.explained = bad, explained
            below = sorted({low for (low, high) in self.graph.chains if high == o})
            add("E", -S["explained"] * explained / bad if bad else 0, f"In {percent(explained / bad if bad else 0)} of its failed or slow steps, a service it calls was in trouble too ({', '.join(below[:5])})", traces=[t for (low, high), ways in self.graph.chains.items() if high == o for w in ways for t in w.examples])
        else:
            cannot("C", S["coverage"], "no stored trace shows which requests pass through it")
        if not mine and enough(self.sig, o):
            add("N", -S["no_sign"], f"It answered {number(self.sig.requests[o])} requests and shows nothing abnormal")
        if mine and at:
            first = [x for t, x in known if x in self.graph.below.get(o, ()) and at - t > timedelta(seconds=self.near(o, x))]
            if first:
                add("L", -S["later"], f"Its signals began after those of {', '.join(first)}, which it calls")
        for part in "OFKTCENL":
            c.points.setdefault(part, 0)
        return c

    # ---------- may it be named? ----------
    def data(self, c: Candidate) -> set[str]:
        return {x.data for x in self.sig.of(c.service).values()} | ({"traces"} if c.origin >= S["origin_minimum"] else set())

    def effect(self, o: str) -> bool:
        bad = lambda s: any(k in self.sig.of(s) for k in ("errors", "latency")) or is_database(s) and "database" in self.sig.of(s)
        return bad(o) or any(low == o and bad(high) for low, high in self.graph.chains)

    def missing(self, c: Candidate, p: Problem) -> list[dict]:
        out = []
        if c.score < S["minimum"]:
            out.append({"condition": "enough evidence", "text": f"The evidence for {c.service} is too weak ({c.score:.0f} points, at least {S['minimum']} are needed).", "wouldHelp": "logs, metrics and traces of all services in this time window"})
        if not self.effect(c.service):
            out.append({"condition": "an effect on requests", "text": "Neither failed requests nor response times are abnormal there.", "wouldHelp": "request counts and traces"})
        if p.traced and c.origin < S["origin_minimum"]:
            out.append({"condition": "a connection to the failed or slow requests", "text": f"The stored traces show that almost none of them starts in {c.service}.", "wouldHelp": "complete traces"})
        elif not p.traced and len(self.data(c)) < 2:
            out.append({"condition": "two kinds of data", "text": f"Only {' and '.join(sorted(self.data(c))) or 'nothing'} speaks for {c.service}, and no trace connects it to the failed or slow requests.", "wouldHelp": f"traces or logs of {c.service}"})
        return out

    def confidence(self, c: Candidate, ranked: list[Candidate], p: Problem) -> tuple[str, list[str]]:
        level = HIGH if c.score >= S["high"] else MEDIUM if c.score >= S["medium"] else LOW
        why = [f"{'Strong' if level == HIGH else 'Medium' if level == MEDIUM else 'Weak'} evidence for {c.service}"]

        def at_most(limit: int, reason: str):
            nonlocal level
            level = min(level, limit)
            why.append(f"{reason} (at most {WORDS[limit]})")

        behind = min((abs(c.score - x.score) for x in ranked if x is not c), default=100)
        if behind < S["close"]:
            at_most(LOW if behind < S["tie"] else MEDIUM, "Another candidate fits almost as well")
        if self.data(c) == {"traces"}:
            at_most(LOW, "Only traces support it")
        if c.service not in self.sig.compared:
            at_most(MEDIUM, "There is no usable earlier window to compare with")
        elif any(x.already for x in self.sig.of(c.service).values()):
            at_most(MEDIUM, "The earlier window already shows the fault")
        t = next((t for t in self.e.trace_counts if t.window == "incident"), None)
        share = self.e.request_coverage.share
        if not p.traced or not t or not t.total:
            at_most(LOW, "No trace shows the way of these requests")
        elif t.incomplete > S["incomplete_many"] * t.total:
            at_most(LOW, "More than half of the traces are incomplete")
        elif t.incomplete > S["incomplete_some"] * t.total:
            at_most(MEDIUM, f"{percent(t.incomplete / t.total)} of the traces are incomplete")
        if p.traced and share is not None and share < S["stored_minimum"]:
            at_most(MEDIUM, "Many counted requests are not stored as traces")
        if not any(self.have.get((c.service, s)) for s in ("logs", "metrics", "traces")):
            at_most(MEDIUM, f"{c.service} sent no data of its own")
        if cut := [x.what for x in self.e.shortened if x.what not in ("error log lines", "opened traces", "traces opened completely")]:  # those are only examples
            at_most(MEDIUM, f"Not everything could be read ({', '.join(cut)})")
        if self.e.scope.preliminary:
            at_most(MEDIUM, "The result is preliminary, because data may still arrive")
        return WORDS[level], why

    def failure(self, c: Candidate) -> str:
        mine = self.sig.of(c.service)
        if self.unreachable(c.service):
            return "not reachable"
        if any(x.exhausted == "memory" for x in mine.values()):
            return "memory"
        if "cpu" in mine and c.origin_slow >= c.origin_failed:
            return "cpu"
        if not c.origin:
            return "errors" if "errors" in mine or "latency" not in mine else "slow"
        return "slow" if c.origin_slow > c.origin_failed else "errors"


# ---------- the whole answer ----------
def analyse(e: EvidenceSet, sig: Signals) -> dict:
    graph = Graph(e)
    s = _Scorer(e, sig, graph)
    found = problems(e, graph)
    # Services in trouble of which no trace is stored: metrics and logs alone. Their candidates have no origin and no coverage.
    seen = {x.owner for x in e.facts.steps if x.window == "incident"}
    if blind := [o for o in sig.abnormal if o not in seen]:
        if any(k in sig.of(o) for o in blind for k in ("errors", "latency")):
            found.append(Problem(tuple(sorted(blind)), [], [], [], traced=False))
    out, usual = [], 0
    for p in found:
        owners = sorted({o for q in p.all for o in q.owners} | set(p.roots))
        involved = [o for o in owners if sig.of(o)]
        if not any(s.effect(o) for o in p.roots) or p.traced and p.requests < S["group_requests"]:
            usual += p.requests  # failures or slow requests as there always are
            continue
        p.candidates = sorted((s.score(o, p, involved) for o in owners), key=lambda c: (-c.score, -c.origin, s.began(c.service) or e.scope.end, -len(sig.kinds(c.service)), c.service))
        best = p.candidates[0]
        named = [c for c in p.candidates if best.score - c.score < S["tie"] and not s.missing(c, p)] if best.score else []
        if named and s.missing(best, p) and best.score - named[0].score > 0:
            named = []  # the best one lacks a condition: naming the second one would hide that
        out.append((p, named))
    out.sort(key=lambda x: (not x[1], -x[0].candidates[0].score, -x[0].requests, x[0].roots))
    causes = {c.service for _, named in out for c in named}
    services = sorted(set(e.services) | {o for x in e.facts.steps for o in (x.owner,)} | set(sig.abnormal))
    reached = {c: {x["service"] for x in impact(c, services, graph, sig, set()) if x["label"] in (DIRECT, INDIRECT)} | {c} for c in causes}
    result = []
    for n, (p, named) in enumerate(out[:MAX_PROBLEMS], 1):
        mine = {c.service for c in named}
        elsewhere = set().union(*(reached[c] for c in causes - mine)) if causes - mine else set()
        result.append({
            "problem": n, "requests": p.requests, "failedRequests": sum(q.requests for q in p.failed), "slowRequests": sum(q.requests for q in p.slow), "connectedByTraces": p.traced,
            "answer": SUSPECTED if named else INSUFFICIENT,
            "causes": [_cause(c, s, p, impact(c.service, services, graph, sig, elsewhere)) for c in named],
            "missing": [] if named else s.missing(p.candidates[0], p) or [{"condition": "a clear first place", "text": "The best candidates lack a condition.", "wouldHelp": "complete traces"}],
            "candidates": [_candidate(c) for c in p.candidates[:MAX_CANDIDATES]], "moreCandidates": max(0, len(p.candidates) - MAX_CANDIDATES),
        })
    return _answer(e, sig, graph, services, result, usual) | {"moreProblems": max(0, len(out) - MAX_PROBLEMS)}


def _candidate(c: Candidate) -> dict:
    return {"service": c.service, "points": round(c.score, 1), "parts": {k: round(c.points[k], 1) for k in "OFKTCENL"}, "originFailed": round(c.origin_failed, 4), "originSlow": round(c.origin_slow, 4), "requests": c.seen, "badSteps": c.bad, "explainedSteps": c.explained,
            "supports": c.supports, "opposes": c.opposes, "couldNotBeJudged": c.unjudged, "note": NOT_A_CHANCE}


def _cause(c: Candidate, s: _Scorer, p: Problem, hit: list[dict]) -> dict:
    word, why = s.confidence(c, p.candidates, p)
    if len(hit) > MAX_TOLD:  # very many services: those without a fault are in the list of all services anyway
        hit = [x for x in hit if x["label"] not in (NO_FAULT_SEEN, NOT_KNOWN)]
        if len(hit) > MAX_TOLD:  # and separate problems are in the impact over all causes
            hit = [x for x in hit if x["label"] != SEPARATE]
    return {"service": c.service, "failure": (kind := s.failure(c)), "title": f"{'Failures' if c.origin_failed >= c.origin_slow and kind != 'slow' else 'Slow requests'} probably start in {c.service}: it {FAULT_KINDS[kind]}",
            "confidence": word, "confidenceReasons": why, "level": "hypothesis", "impact": hit, "open": "Why it stopped is not known." if kind == "not reachable" else None}


def _answer(e: EvidenceSet, sig: Signals, graph: Graph, services: list[str], found: list[dict], usual: int) -> dict:
    observed = [{"service": o, "signal": k, "level": "observed fault" if x.fault else "observed anomaly", "text": x.text, "data": x.data, "began": x.began.isoformat() if x.began else None, "records": x.records, "examples": list(x.ids)}
                for o, mine in sig.abnormal.items() for k, x in sorted(mine.items(), key=lambda kv: (*KINDS, "crash").index(kv[0]))]
    counted = max(sig.requests.values(), default=0)
    missing = [m for p in found for m in p["missing"]]
    if any(p["causes"] for p in found):
        answer, reason = SUSPECTED, " ".join(f"{c['title']}. Confidence: {c['confidence']}." for p in found for c in p["causes"])
    elif observed:
        answer = INSUFFICIENT
        missing = missing or [{"condition": "a connection to failed or slow requests", "text": "No failed or slow request in the stored traces is connected to what was observed.", "wouldHelp": "traces of the requests in this time window"}]
        reason = "Something abnormal was observed, but the data does not show a cause. " + " ".join(m["text"] for m in missing)
    elif counted < S["requests"]:
        answer, reason = INSUFFICIENT, f"Too few requests to judge: {number(counted)} in this time window, at least {S['requests']} are needed."
        missing = [{"condition": "enough requests", "text": reason, "wouldHelp": "a longer time window, or more traffic"}]
    elif sig.unchanged:
        answer, reason = INSUFFICIENT, f"Requests failed, but not more often than before, so nothing shows a change. {'; '.join(sig.unchanged[:3])}."
        missing = [{"condition": "a change compared with earlier", "text": reason, "wouldHelp": "a time window that contains the beginning of the failures"}]
    else:
        answer, reason = NO_FAULT, f"No fault found in {number(counted)} requests. This does not prove that every service is healthy."
    status = [{"service": x, "status": "abnormal" if sig.of(x) else "no observed fault" if enough(sig, x) else "not known", "requests": round(sig.requests.get(x, 0))} for x in services]
    return {"answer": answer, "reason": reason, "observed": observed, "problems": found, "missing": missing, "services": status, "dependencies": graph.calls, "unchangedFailures": list(sig.unchanged), "usualFailedOrSlowRequests": usual}
