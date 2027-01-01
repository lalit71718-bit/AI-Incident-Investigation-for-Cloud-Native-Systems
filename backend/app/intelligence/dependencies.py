"""Who calls whom, and who was affected. Only from real traces: neither the same minute nor a name in a log text connects two services."""
from __future__ import annotations

from collections import defaultdict

from .anomalies import Signals
from .evidence import Chain, EvidenceSet
from .settings import SCORING as S

CAUSE = "suspected cause"
OBSERVED, CALLER_ONLY = "observed", "seen by caller only"
DIRECT, INDIRECT, POSSIBLY, SEPARATE, NO_FAULT, NOT_KNOWN = "direct", "indirect", "possibly affected", "separate problem", "no observed fault", "not known"


def calls(e: EvidenceSet) -> list[dict]:
    """One entry per caller and called service or database. A target that sent data in any window of the run is an observed one."""
    found: dict = defaultdict(lambda: {"earlier": [0, 0], "lead": [0, 0], "incident": [0, 0], "observed": False, "silent": 0})
    for c in e.facts.calls:
        x = found[c.caller, c.target]
        x[c.window][0] += c.calls
        x[c.window][1] += c.failed
        x["observed"] = x["observed"] or c.observed
        if not c.observed and c.window == "incident":
            x["silent"] += c.calls
    return [{"caller": a, "target": b, "kind": OBSERVED if x["observed"] else CALLER_ONLY, "calls": x["incident"][0], "failed": x["incident"][1], "callsEarlier": x["earlier"][0], "failedEarlier": x["earlier"][1], "withoutDataOfTheTarget": x["silent"]}
            for (a, b), x in sorted(found.items())]


class Graph:
    def __init__(self, e: EvidenceSet):
        self.calls = calls(e)
        self.below: dict[str, set[str]] = defaultdict(set)
        for c in self.calls:
            self.below[c["caller"]].add(c["target"])
        self.chains: dict[tuple[str, str], list[Chain]] = defaultdict(list)
        for c in e.facts.chains:
            if c.path[0] != c.path[-1]:
                self.chains[c.path[0], c.path[-1]].append(c)

    def shared(self, low: str, high: str) -> int:
        """Requests in which a bad step of `low` lies inside a bad step of `high`. One request can use two ways, so ways are not added up."""
        return max((c.requests for c in self.chains.get((low, high), ())), default=0)

    def reaches(self, caller: str, target: str) -> bool:
        seen, todo = {caller}, [caller]
        while todo:
            for x in self.below.get(todo.pop(), ()):
                if x == target:
                    return True
                if x not in seen:
                    seen.add(x)
                    todo.append(x)
        return False


def summary(problems: list[dict], services: list[dict]) -> list[dict]:
    """One line per service over all named causes: the strongest connection counts. Without a named cause nothing is called affected."""
    order = {DIRECT: 0, INDIRECT: 1, POSSIBLY: 2, SEPARATE: 3}
    causes = [(p["problem"], c) for p in problems for c in p["causes"]]
    named = {c["service"] for _, c in causes}
    out = []
    for s in services:
        x = {"service": s["service"], "label": NOT_KNOWN, "cause": None, "requests": 0, "path": [], "traces": []}
        hits = sorted(((order[i["label"]], -i["requests"], n, c["service"], i) for n, c in causes for i in c["impact"] if i["service"] == s["service"] and i["label"] in order), key=lambda h: h[:4])
        if s["service"] in named:
            x |= {"label": CAUSE, "text": "The failed or slow requests probably start here."}
        elif hits:
            _, _, n, cause, i = hits[0]
            x |= {k: i[k] for k in ("label", "requests", "path", "traces")} | {"cause": None if i["label"] == SEPARATE else cause}
            x["text"] = {DIRECT: f"It calls {cause}; {i['requests']} requests prove the effect.", INDIRECT: f"It is reached over {' > '.join(i['path'][1:-1])}; {i['requests']} requests prove the effect.",
                         POSSIBLY: f"It is abnormal and there is a way to {cause}, but {'no request proves' if not i['requests'] else 'fewer than ' + str(S['impact_traces']) + ' requests prove'} an effect.",
                         SEPARATE: "It is abnormal, but no trace connects it to a named cause."}[i["label"]]
        elif s["status"] == "abnormal" and causes:
            x |= {"label": SEPARATE, "text": "It is abnormal, but no trace connects it to a named cause."}
        elif s["status"] == "abnormal":
            x["text"] = "It is abnormal. No cause was named, so its part in the incident is open."
        elif s["status"] == NO_FAULT:
            x |= {"label": NO_FAULT, "text": f"{s['requests']} requests and nothing abnormal. This is not a proof that it is healthy."}
        else:
            x["text"] = "Too little data to say anything."
        out.append(x)
    return out


def enough(sig: Signals, service: str) -> bool:
    return sig.requests.get(service, 0) >= S["requests"]


def impact(cause: str, services, graph: Graph, sig: Signals, explained_elsewhere: set[str]) -> list[dict]:
    """What the named cause did to every other service and database."""
    out = []
    for s in services:
        if s == cause:
            continue
        ways = [c for c in graph.chains.get((cause, s), ()) if c.requests >= S["impact_traces"]]
        way = next((c for c in ways if len(c.path) == 2), None) or min(ways, key=lambda c: (-c.requests, len(c.path), c.path), default=None)
        few = max(graph.chains.get((cause, s), ()), key=lambda c: c.requests, default=None)
        x = {"service": s, "label": NOT_KNOWN, "requests": 0, "path": [], "traces": []}
        if way:
            x |= {"label": DIRECT if len(way.path) == 2 else INDIRECT, "requests": way.requests, "path": list(reversed(way.path)), "traces": list(way.examples)}
        elif sig.of(s):
            path = few is not None or s not in explained_elsewhere and graph.reaches(s, cause)
            x["label"] = POSSIBLY if path else SEPARATE
            if few and x["label"] == POSSIBLY:
                x |= {"requests": few.requests, "path": list(reversed(few.path)), "traces": list(few.examples)}
        elif enough(sig, s):
            x["label"] = NO_FAULT
        out.append(x)
    return out
