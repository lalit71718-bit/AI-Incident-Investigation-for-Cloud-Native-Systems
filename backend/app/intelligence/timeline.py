"""What happened when? Built from the times in the telemetry. The only times of AEGIS itself are the reported start and the creation of the incident.

Every entry says how exactly its time is known and names the records behind it (`cites`, which citations.py turns into items of the snapshot).
A record without a usable time of its own is never placed on the timeline. What the data cannot show is said in `notKnown`, not filled in."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from statistics import median

from .anomalies import Signals, cpu_high, memory_high, number
from .evidence import EvidenceSet
from .scope import SETTLED
from .settings import SCORING as S, TIMELINE as T, slower

MAX_EVENTS, MAX_CHANGES = 100, 10
BEGIN = {"errors": "Requests begin to fail", "latency": "Requests become slow", "logs": "Error lines begin", "crash": "A crash or full memory is logged", "cpu": "CPU use rises", "memory": "Memory use is high", "health": "Not reachable", "database": "The database has a problem"}
KIND = {"cpu": "metric", "memory": "metric", "crash": "logs"}
ENOUGH = f"at least {T['recovery_requests']} good requests over at least {T['recovery_seconds'] // 60} minutes"
RECOVERED, NOT_SHOWN, NOTHING = "recovered", "not shown", "nothing to recover from"
KEEP = ("incident", "created", "first-signal", "recovered", "telemetry-stops")  # never left out when there are too many


def _t(x: datetime | None) -> str | None:
    return x.isoformat() if x else None


def warn(analysis: dict) -> None:
    """A named cause that calls a service whose traces stopped may be blamed for time or failures of that service. The points stay as they are, but it is said."""
    silent = {x["service"] for x in analysis["timeline"]["notKnown"] if x["signal"] == "traces"}
    for p in analysis["problems"]:
        for c in p["causes"]:
            below = sorted({d["target"] for d in analysis["dependencies"] if d["caller"] == c["service"]} & silent - {c["service"]})
            if below:
                c["open"] = " ".join(filter(None, [c["open"], f"{', '.join(below[:5])}, which {c['service']} calls, sent no traces any more. The trouble may lie there instead: the stored data cannot tell the two apart."]))


def build(e: EvidenceSet, sig: Signals, analysis: dict, created: datetime | None) -> dict:
    return _Builder(e, sig, analysis, created).build()


class _Builder:
    def __init__(self, e: EvidenceSet, sig: Signals, analysis: dict, created: datetime | None):
        self.e, self.sig, self.a, self.created, self.events = e, sig, analysis, created, []
        self.steps = {(s.owner, s.window, s.seen_by): s for s in e.facts.steps}
        self.cover = {(c.service, c.signal, c.window): c for c in e.coverage}
        self.series: dict = defaultdict(lambda: defaultdict(list))
        for r in e.readings:
            self.series[r.service, r.measure][r.name, r.labels].append(r)

    def add(self, at: datetime, kind: str, service: str | None, text: str, cites: list, within: float = 0, by: str = "telemetry") -> None:
        s = self.e.scope
        self.events.append({"at": at, "kind": kind, "service": service, "text": text, "withinSeconds": round(within, 1), "timeFrom": by, "beforeTheIncident": at < s.start, "cites": cites})

    def build(self) -> dict:
        undated = self.beginnings()
        self.failed_requests()
        self.health_changes()
        self.readings_back()
        recovery = self.recovery()
        silent = self.silent()
        s = self.e.scope
        self.add(s.start, "incident", None, "Reported start of the incident", [("incident",)], by="incident")
        if self.created:
            self.add(self.created, "created", None, "The incident was created in AEGIS", [("incident",)], by="AEGIS")
        order = sorted(self.events, key=lambda x: (x["at"], x["kind"] not in KEEP, x["kind"], x["service"] or "~"))
        left = max(0, len(order) - MAX_EVENTS)
        if left:
            must = [x for x in order if x["kind"] in KEEP]
            rest = [x for x in order if x["kind"] not in KEEP][:max(0, MAX_EVENTS - len(must))]
            order = [x for x in order if x in must or x in rest]
        return {"events": [x | {"at": _t(x["at"])} for x in order], "leftOut": left, "undated": undated, "recovery": recovery, "notKnown": silent}

    # ---------- beginnings ----------
    def beginnings(self) -> list[dict]:
        dated, undated = [], []
        for o, mine in self.sig.abnormal.items():
            for k, x in mine.items():
                cites = [("signal", o, k)]
                if x.began is None:
                    undated.append({"service": o, "signal": k, "text": f"{x.text}. When it began is not known: its records have no usable time of their own.", "cites": cites})
                    continue
                b = next((b for b in self.e.facts.began if b.owner == o and b.at == x.began and b.what == ("slow" if k == "latency" else "failed")), None)
                dated.append((x.began, o, k, x, ([("record", b.id)] if b else []) + cites))
        for at, o, k, x, cites in dated:
            if k != "health":  # its single changes are shown
                self.add(at, KIND.get(k, k), o, f"{BEGIN[k]}. {x.text}", cites, x.within_s)
        if dated:
            at, o, k, x, cites = min(dated, key=lambda d: (d[0], d[3].within_s, d[1], d[2]))
            others = sorted({s for t, s, _, y, _ in dated if s != o and (t - at).total_seconds() <= max(x.within_s, y.within_s, S["same_time_s"])})
            self.add(at, "first-signal", o, f"First abnormal signal: {BEGIN[k].lower()}" + (f". At about the same time: {', '.join(others[:5])}" if others else ""), cites, x.within_s)
        return undated

    def failed_requests(self) -> None:
        for p in self.a["problems"]:
            for what, n, pick in (("failed", p["failedRequests"], lambda q: q.failed), ("slow", p["slowRequests"], lambda q: q.slow and not q.failed)):
                roots = {c["service"] for c in p["candidates"] if c["originFailed" if what == "failed" else "originSlow"]}
                mine = [q for q in self.e.facts.patterns if pick(q) and roots & set(q.origins if what == "failed" else q.slow_by)]
                if not mine:
                    continue
                for word, q, at in (("First", min(mine, key=lambda q: q.first), min(q.first for q in mine)), ("Last", max(mine, key=lambda q: q.last), max(q.last for q in mine))):
                    self.add(at, f"{what}-traces", None, f"{word} {what} request of problem {p['problem']} in the stored traces ({number(n)} in total)", [("pattern", q), ("problem", p["problem"])])

    # ---------- metrics ----------
    def health_changes(self) -> None:
        for (o, measure), series in sorted(self.series.items()):
            if measure != "health":
                continue
            changes = []
            for g in series.values():
                every = self.sig.every.get(o, 0)
                for a, b in zip([None, *g], g):
                    if b.window == "earlier" or not b.own_time or a and bool(a.value) == bool(b.value):
                        continue
                    if a or not b.value:
                        changes.append((b.at, "Reachable again" if b.value else "Not reachable any more" if a else "Not reachable since the first reading", every if a else 0, [("record", b.ids[0]), *([("record", a.ids[0])] if a else []), ("readings", o, "health")]))
            for at, text, within, cites in sorted(changes, key=lambda c: c[0])[:MAX_CHANGES]:
                self.add(at, "health-change", o, text, cites, within)

    def readings_back(self) -> None:
        """CPU and memory that are normal again until the end of the window. They are shown, but do not decide about recovery."""
        self.high = []
        for o, mine in self.sig.abnormal.items():
            for measure, high in (("cpu", cpu_high), ("memory", memory_high)):
                x = mine.get(measure)
                if not x:
                    continue
                g = next((g for g in self.series[o, measure].values() if any(set(r.ids) & set(x.ids) for r in g)), [])
                earlier = [r.value for r in g if r.window == "earlier"] or [r.value for h in self.series[o, measure].values() for r in h if r.window == "earlier"]
                usual, now = median(earlier) if earlier else None, [r for r in g if r.window != "earlier"]
                bad = [i for i, r in enumerate(now) if high(r.value, usual)]
                after = now[bad[-1] + 1:] if bad else []
                if len(after) >= 2 and all(r.own_time for r in after[:1]):
                    self.add(after[0].at, "metric", o, f"{'CPU' if measure == 'cpu' else 'Memory'} use is normal again", [("record", after[0].ids[-1]), ("signal", o, measure)], self.sig.every.get(o, 0))
                else:
                    self.high.append((o, measure))

    # ---------- recovery ----------
    def ends(self, o: str, what: str):
        """The end of failed or slow requests, seen in the traces. None: the traces cannot tell."""
        found = [x for x in self.e.facts.ended if x.owner == o and x.what == what]
        before = [s for s in self.e.facts.steps if s.owner == o and s.window == "earlier"]
        usual = sum(s.total for s in before), sum(s.failed for s in before)
        for x in found:
            if self.fine(what, x.after, x.after - x.good, usual[1] / usual[0] if usual[0] >= S["requests"] else 0) or x is found[-1]:
                return {"last": x.at, "at": x.next, "seen": x.seen, "good": x.good, "within": 0.0, "cites": [("record", x.id), *([("record", x.next_id)] if x.next_id else []), ("steps", o)]}
        return None

    def fine(self, what: str, n: float, bad: float, usual: float) -> bool:
        """The same rules as for an abnormal signal, for the time after a possible end."""
        if what == "slow":
            return bad < S["database_calls"] or bad / n <= T["slow_share"]
        return bad < S["failures"] or bad / n - usual < S["error_points"] or bad / n < S["error_times"] * usual

    def minutes(self, o: str, what: str):
        """The same from request counters or histograms: only known to the minute."""
        source = "counter" if what == "failed" else "histogram"
        by: dict = defaultdict(lambda: [0.0, 0.0, None, 0])
        for r in self.e.requests:
            if r.service == o and r.source == source and r.window != "earlier":
                m = by[r.minute]
                m[0], m[1], m[2], m[3] = m[0] + r.total, m[1] + r.server_errors, r.p95_ms if r.p95_ms is not None else m[2], r.ref.ids[-1]
        before = [r for r in self.e.requests if r.service == o and r.source == source and r.window == "earlier"]
        n0 = sum(r.total for r in before)
        usual = sum(r.server_errors for r in before) / n0 if n0 >= S["requests"] else 0
        p95 = next((x.p95_ms for x in self.e.latency if x.service == o and x.window == "earlier"), None)
        ms = sorted(by.items())
        trouble = lambda m: m[1] > 0 and not self.fine("failed", m[0], m[1], usual) if what == "failed" else slower(m[2], p95)
        hits = [i for i, (_, m) in enumerate(ms) if (m[1] > 0 if what == "failed" else slower(m[2], p95))]
        if not hits:
            return None
        for i in range(hits[0] + 1, len(ms) + 1):
            rest = [m for _, m in ms[i:]]
            n, bad = sum(m[0] for m in rest), sum(m[1] for m in rest)
            if not any(map(trouble, rest)) and (what == "slow" or not rest or self.fine("failed", n, bad, usual)):
                every = self.sig.every.get(o, 0)
                seen = self.cover.get((o, "metrics", "incident"))
                return {"last": ms[i - 1][0], "at": ms[i][0] if rest else None, "seen": seen.last if seen and rest else None, "good": n - bad, "within": 60.0 + every, "cites": [("requests", o), ("record", ms[i - 1][1][3]), *([("record", ms[i][1][3])] if rest else [])]}
        return None

    def reachable(self, o: str):
        """Reachable again until the end of the window, in all series. No requests are counted here."""
        out = None
        for g in self.series[o, "health"].values():
            now = [r for r in g if r.window != "earlier"]
            zeros = [i for i, r in enumerate(now) if not r.value]
            if not zeros:
                continue
            after = now[zeros[-1] + 1:]
            x = {"last": now[zeros[-1]].at, "at": after[0].at if after else None, "seen": after[-1].at if after else None, "good": None, "within": self.sig.every.get(o, 0), "cites": [("record", now[zeros[-1]].ids[0]), *([("record", after[0].ids[0])] if after else []), ("readings", o, "health")]}
            if out is None or x["at"] is None or out["at"] and x["at"] > out["at"]:
                out = x
        return out

    def recovery(self) -> dict:
        services = []
        for o, mine in self.sig.abnormal.items():
            parts = []
            wants = [what for what, there in (("failed", "errors" in mine or "database" in mine and mine["database"].fault), ("slow", "latency" in mine or "database" in mine and not mine["database"].fault and not mine["database"].exhausted)) if there]
            for what in wants:
                a, b = self.ends(o, what), self.minutes(o, what)
                late = b and a and a["at"] and (b["at"] is None or b["at"] > a["at"] + timedelta(seconds=b["within"]))  # counters see requests that are not stored as traces
                parts.append((what, b if late or not a else a))
            if "health" in mine:
                parts.append(("not reachable", self.reachable(o)))
            if parts:
                services.append(self.judge(o, parts))
        for x in services:
            if x["status"] == RECOVERED:
                self.add(x["_at"], "recovered", x["service"], x["text"], x["cites"], x["withinSeconds"])
        done = [x for x in services if x["status"] == RECOVERED]
        out = {"rule": f"Normal again until the end of the window, seen in {ENOUGH}.", "services": services, "at": None, "withinSeconds": None, "secondsAfterStart": None, "stillHigh": [{"service": o, "signal": m, "cites": [("signal", o, m)]} for o, m in self.high]}
        if not services:
            out |= {"status": NOTHING, "text": "No failed or slow request and no unreachable service was found.", "cites": [("incident",)]}
        elif len(done) == len(services):
            last = max(done, key=lambda x: (x["_at"], x["service"]))
            out |= {"status": RECOVERED, "at": last["at"], "withinSeconds": last["withinSeconds"], "secondsAfterStart": round((last["_at"] - self.e.scope.start).total_seconds(), 1), "cites": last["cites"],
                    "text": f"All services that had failed or slow requests are normal again; the last one was {last['service']}." + (f" Still high: {', '.join(f'{o} {m}' for o, m in self.high[:5])}." if self.high else "")}
            self.add(last["_at"], "recovered", None, out["text"], last["cites"], last["withinSeconds"])
        else:
            open_ = [x for x in services if x["status"] != RECOVERED]
            out |= {"status": NOT_SHOWN, "text": f"Recovery is not shown for {', '.join(x['service'] for x in open_[:10])}" + (f" and {len(open_) - 10} more." if len(open_) > 10 else "."), "cites": [c for x in open_[:5] for c in x["cites"]]}
        for x in services:
            del x["_at"]
        return out

    def judge(self, o: str, parts: list) -> dict:
        x = {"service": o, "status": NOT_SHOWN, "at": None, "withinSeconds": None, "lastSeen": None, "goodRequestsAfter": None, "observedSeconds": None, "_at": None}
        cites = [c for _, p in parts if p for c in p["cites"]] or [("signal", o, k) for k in self.sig.of(o)]
        if any(p is None for _, p in parts):
            return x | {"text": "The records have no usable time of their own, so an end cannot be shown.", "cites": cites}
        last = max(p["last"] for _, p in parts)
        x["lastSeen"] = _t(last)
        names = {"failed": "failed request", "slow": "slow request", "not reachable": "reading without an answer"}
        end = max(parts, key=lambda p: p[1]["last"])
        since = f"The last {names[end[0]]} was at {last:%H:%M:%S} UTC"
        if any(p["at"] is None for _, p in parts):
            return x | {"goodRequestsAfter": 0, "observedSeconds": 0, "text": f"{since}. No good one followed in this time window.", "cites": cites}
        at = max(p["at"] for _, p in parts)
        counted = [p for _, p in parts if p["good"] is not None]
        good = min((p["good"] for p in counted), default=0)
        seconds = max(0.0, (min(p["seen"] or at for _, p in parts) - at).total_seconds())
        x |= {"goodRequestsAfter": round(good), "observedSeconds": round(seconds, 1), "cites": cites}
        if not counted:
            return x | {"text": f"Reachable again from {at:%H:%M:%S} UTC, but no request was seen that shows that it works."}
        if good >= T["recovery_requests"] and seconds >= T["recovery_seconds"]:
            return x | {"status": RECOVERED, "at": _t(at), "_at": at, "withinSeconds": round(max(p["within"] for _, p in parts), 1), "text": f"Normal again. {since}; {number(good)} good requests followed over {seconds / 60:.1f} minutes."}
        return x | {"text": f"{since}. After it, only {number(good)} good request(s) over {seconds / 60:.1f} minutes were seen; {ENOUGH} are needed."}

    # ---------- what cannot be known ----------
    def silent(self) -> list[dict]:
        """Services whose traces or metrics stop. What their callers saw is shown, but it never says what happened inside."""
        e, s, out = self.e, self.e.scope, []
        until = min(s.end, s.read_at - SETTLED) if s.preliminary else s.end
        for o in e.services:
            for signal in ("traces", "metrics"):
                windows = [c for w in ("earlier", "lead", "incident") if (c := self.cover.get((o, signal, w)))]
                before, last = windows[0] if windows else None, max((c.last for c in windows if c.last), default=None)
                if not before or not before.count or last is None or any(c.status == "no longer stored" for c in windows):
                    continue
                quiet = (until - last).total_seconds()
                expected = before.count / (s.lead - s.earlier).total_seconds() * quiet
                if quiet < T["silent_seconds"] or expected < T["silent_records"]:
                    continue
                out.append(self.describe(o, signal, last, expected))
                self.add(last, "telemetry-stops", o, f"Last {signal} of {o}. After it, about {number(round(expected))} records were to be expected until the end of the window, and none came", [("coverage", o, signal)])
        return out[:MAX_CHANGES * 2]

    def describe(self, o: str, signal: str, last: datetime, expected: float) -> dict:
        x = {"service": o, "signal": signal, "lastRecord": _t(last), "expectedRecords": round(expected), "cites": [("coverage", o, signal)]}
        rest = [k for k in ("traces", "metrics", "logs") if k != signal and (c := self.cover.get((o, k, "incident"))) and c.count and c.last > last]
        x["stillSends"] = rest
        if signal == "metrics":
            return x | {"seenByCallers": [], "cannotBeEstablished": [f"CPU, memory and reachability of {o} after {last:%H:%M:%S} UTC", "whether the service stopped or only its metrics"]}
        callers, seen = [c for c in self.a["dependencies"] if c["target"] == o], []
        calls = self.steps.get((o, "incident", "callers"))
        if calls:
            text = f"Its callers recorded {number(calls.total)} calls for which {o} sent no step of its own: {number(calls.failed)} failed, the slowest 5% took {number(calls.p95_ms or 0)} ms or more"
            seen.append({"caller": None, "text": text, "cites": [("steps", o)]})
        for c in callers:
            mine = self.sig.of(c["caller"])
            for k in (k for k in ("errors", "latency", "logs") if k in mine):
                y = mine[k]
                seen.append({"caller": c["caller"], "text": f"{BEGIN[k]}" + (f" at {y.began:%H:%M:%S} UTC" if y.began else "") + f". {y.text}", "cites": [("signal", c["caller"], k)]})
            if not mine:
                seen.append({"caller": c["caller"], "text": "Shows nothing abnormal" if self.sig.requests.get(c["caller"], 0) >= S["requests"] else "Too few requests to judge", "cites": [("service", c["caller"])]})
            if c["callsEarlier"] and not c["calls"]:
                seen.append({"caller": c["caller"], "text": f"Called {o} {number(c['callsEarlier'])} times in the earlier window; in the incident window no trace shows a call", "cites": [("calls", c["caller"], o)]})
        troubled = [c["caller"] for c in callers if self.sig.of(c["caller"])]
        cannot = [f"whether {o} failed or became slower itself after {last:%H:%M:%S} UTC", f"when {o} was normal again"]
        if not calls:
            cannot.insert(0, f"whether requests still reached {o}, or nobody called it any more")
        if troubled and not any(p["causes"] for p in self.a["problems"]):
            cannot.append(f"whether {o} caused the trouble of {', '.join(troubled[:5])}: missing data is no proof of a fault")
        for c in (c for c in troubled if "latency" in self.sig.of(c)):
            cannot.append(f"whether the extra time of {c} was spent in {c} itself or in waiting for {o}: without the steps of {o} both look the same")
        if not rest:
            cannot.append(f"whether {o} stopped or only its telemetry")
        return x | {"seenByCallers": seen[:MAX_CHANGES], "cannotBeEstablished": cannot}
