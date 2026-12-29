"""Failure Rehearsal, the calculation: adds a pretend failure to a copy of normal telemetry. Nothing here touches the database.

It works on the rows of telemetry_records and knows only what the normal data shows: who calls whom, how long it takes and how it is recorded.
A pretend failure is simpler than a real one. It assumes that a caller fails when the service it needs fails, and waits when that service is slow."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

SLOW_MS, REFUSED_MS, ERROR_MS = 2000.0, 2.0, 3.0
READING_S = 15
CODES = ("http.response.status_code", "http.status_code")
ENTRY, CALL = ("server", "consumer"), ("client", "producer")
LATENCY = ("http.server.request.duration", "http.server.duration", "http_server_request_duration_seconds", "http_request_duration_seconds")
REQUESTS = ("http_requests_total", "http_server_requests_total")
REFUSED = "ConnectionError: connection refused"
KINDS = {"errors": "answers with errors", "slow": "becomes slow", "down": "stops completely"}
FIXES = {
    "names": "Record the name of the called service in every call (the OpenTelemetry field peer.service).",
    "health": "Send a health reading of this service every 15 seconds (a metric with the name up: 1 is working, 0 is not).",
    "traces": "Let this service send its own traces.",
    "connect": "Record connecting to the database as a step of its own, so that a refused connection can be seen.",
}


@dataclass(frozen=True)
class Target:
    name: str
    hidden: bool = False  # it is called, but sends nothing itself: only its address is known

    @property
    def database(self) -> bool:
        return self.name.startswith("db:")


def database(s: dict) -> str | None:
    a = s["attributes"]
    return a.get("db.system.name") or a.get("db.system")


def address(s: dict) -> str | None:
    """Host and port that a call goes to."""
    a = s["attributes"]
    if peer := a.get("peer.service"):
        return str(peer)
    url = str(a.get("url.full") or a.get("http.url") or "")
    if "://" in url:
        return url.split("://", 1)[1].split("/", 1)[0].split("?", 1)[0].rsplit("@", 1)[-1] or None
    host, port = a.get("server.address") or a.get("net.peer.name"), a.get("server.port") or a.get("net.peer.port")
    return f"{host}:{port}" if host and port else host


def children(spans: list[dict]) -> dict[tuple, list[dict]]:
    out = defaultdict(list)
    for s in spans:
        if s["parent_span_id"]:
            out[s["trace_id"], s["parent_span_id"]].append(s)
    for v in out.values():
        v.sort(key=lambda s: (s["ts"], s["id"]))
    return out


def book(spans: list[dict]) -> dict[str, str]:
    """Address -> service, learned from calls that were answered by a service which sends traces."""
    kids, seen = children(spans), defaultdict(Counter)
    for s in spans:
        if s["kind_"] in CALL and not database(s) and (a := address(s)):
            for c in kids[s["trace_id"], s["span_id"]]:
                if c["kind_"] in ENTRY and c["service"] != s["service"]:
                    seen[a][c["service"]] += 1
    return {a: n.most_common(1)[0][0] for a, n in seen.items()}


def targets(spans: list[dict], most: int = 8) -> list[Target]:
    """The services that answer requests, the databases, and those that are called but send nothing. The busiest first."""
    known, seen = book(spans), Counter()
    senders = {s["service"] for s in spans}
    for s in spans:
        if s["kind_"] in ENTRY:
            seen[Target(s["service"])] += 1
        elif s["kind_"] in CALL:
            if db := database(s):
                seen[Target(f"db:{db}")] += 1
            elif (a := address(s)) and a not in known and a not in senders:
                seen[Target(a, True)] += 1
    # The address behind the last sender is often somebody else's, for example a bank: it counts as hidden as well, because AEGIS cannot know.
    order = {t: n for n, t in enumerate(sorted(seen, key=lambda t: (-seen[t], t.name))[:most])}
    return sorted(order, key=lambda t: (t.hidden, t.database, order[t]))


class Pretend:
    """One pretend failure on the records of the incident window. The given rows stay as they are; `changed`, `gone` (ids), `new` and `series` say what is different."""

    def __init__(self, rows: list[dict], target: Target, kind: str, known: dict[str, str], fixes: frozenset[str] = frozenset(), before: dict | None = None, window: tuple[datetime, datetime, datetime] | None = None):
        self.target, self.kind, self.known, self.fixes, self.window = target, kind, known, fixes, window
        self.rows = [r | {"attributes": dict(r["attributes"])} for r in rows]
        self.spans = [r for r in self.rows if r["kind"] == "span"]
        self.kids = children(self.spans)
        self.first = {(s["trace_id"], s["span_id"]) for s in self.spans}
        self.gone: set[int] = set()
        self.touched: set[int] = set()
        self.new: list[dict] = []
        self.series: list[dict] = []
        self.before = before or {}
        self._run()

    @property
    def changed(self) -> list[dict]:
        return [r for r in self.rows if r["id"] in self.touched and r["id"] not in self.gone]

    # ---------- one request ----------
    def _to(self, s: dict) -> str | None:
        a = address(s)
        return self.known.get(a, a)

    @staticmethod
    def _end(s: dict) -> datetime:
        return s["ts"] + timedelta(milliseconds=s["duration_ms"] or 0)

    def _shift(self, s: dict, d: timedelta) -> None:
        s["ts"] += d
        self.touched.add(s["id"])
        for c in self.kids[s["trace_id"], s["span_id"]]:
            self._shift(c, d)

    def _cut(self, s: dict) -> None:
        self.gone.add(s["id"])
        for c in self.kids[s["trace_id"], s["span_id"]]:
            self._cut(c)

    def _until(self, s: dict, end: datetime) -> None:
        s["duration_ms"] = max(0.0, (end - s["ts"]).total_seconds() * 1000)
        self.touched.add(s["id"])

    def _fail(self, s: dict, code: int | None, text: str = "") -> None:
        s["status"] = "error"
        for k in CODES:
            if k in s["attributes"]:
                if code:
                    s["attributes"][k] = code
                else:
                    del s["attributes"][k]
        if text:
            s["attributes"]["exception.type"], s["attributes"]["exception.message"] = text.split(": ", 1)
        self.touched.add(s["id"])

    def _walk(self, s: dict) -> bool:
        """Follows one step and everything below it. True: it failed."""
        mine, kids = s["service"] == self.target.name, self.kids[s["trace_id"], s["span_id"]]
        if s["kind_"] in ENTRY and mine and self.kind == "errors":
            for c in kids:
                self._cut(c)
            self._fail(s, 500)
            self._until(s, s["ts"] + timedelta(milliseconds=ERROR_MS))
            self._log(s)
            return True
        if s["kind_"] in CALL and (r := self._called(s, kids)) is not None:
            return r
        old_end, moved, last = self._end(s), timedelta(0), max((self._end(c) for c in kids), default=s["ts"])
        done: list[tuple[datetime, timedelta]] = []
        for n, c in enumerate(kids):
            was, ended = c["ts"], self._end(c)
            wait = max((d for e, d in done if e <= was), default=timedelta(0))
            if wait:
                self._shift(c, wait)
            failed = self._walk(c)
            now = self._end(c)
            if failed and s["kind_"] != "producer" and not (c["kind_"] == "consumer"):
                for later in kids[n + 1:]:
                    if later["ts"] >= ended:
                        self._cut(later)
                self._fail(s, 502 if s["kind_"] in ENTRY else None)
                self._until(s, now + timedelta(milliseconds=1))
                return True
            if c["kind_"] != "consumer":
                done.append((ended, now - ended))
        if done:
            moved = max(timedelta(0), max(e + d for e, d in done) - last)
        if s["kind_"] in ENTRY and mine and self.kind == "slow":
            moved += timedelta(milliseconds=SLOW_MS)
        if moved:
            self._until(s, old_end + moved)
        return False

    def _called(self, s: dict, kids: list[dict]) -> bool | None:
        """A call that leaves the service. None: the failure is not here, so go on below."""
        t = self.target
        if db := database(s):
            if t.name != f"db:{db}":
                return None
            if self.kind == "slow":
                self._until(s, self._end(s) + timedelta(milliseconds=SLOW_MS))
                return False
            # Most database libraries record a query, not a connection. Without a connection there is no query, so nothing is recorded.
            if "connect" in self.fixes or "connect" in s["name"].lower():
                self._fail(s, None, "OperationalError: connection refused")
                self._until(s, s["ts"] + timedelta(milliseconds=REFUSED_MS))
            else:
                self._cut(s)
                s["duration_ms"] = REFUSED_MS
            return True
        below = next((c for c in kids if c["kind_"] in ENTRY and c["service"] != s["service"]), None)
        if (below["service"] if below else self._to(s)) != t.name:
            if below is None or s["kind_"] == "producer":
                return None
            old, failed = self._end(below), self._walk(below)
            if failed:
                self._fail(s, next((below["attributes"][k] for k in CODES if k in below["attributes"]), None))
            if (d := self._end(below) - old):
                self._until(s, self._end(s) + d)
            return failed
        if "names" in self.fixes:
            s["attributes"]["peer.service"] = t.name
            self.touched.add(s["id"])
        if self.kind == "down":
            for c in kids:
                self._cut(c)
            self._fail(s, None, REFUSED)
            self._until(s, s["ts"] + timedelta(milliseconds=REFUSED_MS))
            return True
        if below is None:  # it sends nothing itself: only its caller can tell
            if self.kind == "slow":
                self._until(s, self._end(s) + timedelta(milliseconds=SLOW_MS))
                return False
            self._fail(s, 500)
            return True
        old, failed = self._end(below), self._walk(below)
        if failed:
            self._fail(s, 500)
        if (d := self._end(below) - old):
            self._until(s, self._end(s) + d)
        return failed

    # ---------- everything else ----------
    def _log(self, s: dict) -> None:
        self.new.append(_record(s, "log", s["service"], self._end(s)) | {"severity": "ERROR", "body": f"Exception on request {s['name']}", "trace_id": s["trace_id"], "span_id": s["span_id"]})

    def _run(self) -> None:
        t, down = self.target, self.kind == "down"
        for s in self.spans:
            if s["id"] in self.gone or (s["parent_span_id"] and (s["trace_id"], s["parent_span_id"]) in self.first):
                continue
            if down and s["kind_"] in ENTRY and s["service"] == t.name:
                self._cut(s)
            else:
                self._walk(s)
        cut = {(s["trace_id"], s["span_id"]) for s in self.spans if s["id"] in self.gone}
        for r in self.rows:
            if down and r["name"] == "up" and r["kind"] == "metric" and r["service"] == t.name:  # measured from outside, so it still arrives
                r["value"] = 0.0
                self.touched.add(r["id"])
            elif down and r["service"] == t.name or r["kind"] == "log" and (r["trace_id"], r["span_id"]) in cut:
                self.gone.add(r["id"])
        self._counters()
        if "health" in self.fixes:
            self._health()

    def _counters(self) -> None:
        """What the services count themselves must fit to their changed requests, so it is counted again."""
        done, was = defaultdict(list), Counter()
        for s in self.spans:
            if s["kind_"] == "server":
                was[s["service"]] += 1
                if s["id"] not in self.gone:
                    done[s["service"]].append(s)
        changed = {s["service"] for s in self.spans if s["id"] in self.touched | self.gone}
        points = defaultdict(list)
        for r in self.rows:
            if r["kind"] == "metric" and r["name"] in LATENCY + REQUESTS and r["service"] in changed and r["id"] not in self.gone:
                points[r["service"], r["name"]].append(r)
        for (service, name), old in points.items():
            times = sorted({r["ts"] for r in old})
            like = old[0]
            bounds = max((tuple((r["detail"] or {}).get("bounds") or ()) for r in old), key=len)
            scale = 0.001 if like["unit"] == "s" or name.endswith("_seconds") else 1
            share = self._share(service, name, old, was[service])
            self.gone |= {r["id"] for r in old}
            spans = sorted(done[service], key=self._end)
            start = datetime.min.replace(tzinfo=timezone.utc)
            for at in times:
                groups = defaultdict(list)
                for s in spans:
                    if start < self._end(s) <= at:
                        groups[next((str(s["attributes"][k]) for k in CODES if k in s["attributes"]), "500" if s["status"] == "error" else "200")].append(s["duration_ms"])
                start = at
                for code, ms in groups.items():
                    key = f"rehearsal {service} {name} {code}"[:200]
                    r = _record(like, "metric", service, at) | {"name": name, "series": key, "attributes": {"http.status_code": code}}
                    if name in LATENCY:
                        buckets = [0] * (len(bounds) + 1)
                        for v in ms:
                            buckets[next((i for i, b in enumerate(bounds) if v * scale <= b), len(bounds))] += share
                        r |= {"value": sum(ms) * scale * share, "detail": {"count": len(ms) * share, "sum": sum(ms) * scale * share, "bounds": list(bounds), "buckets": buckets}}
                    else:
                        r |= {"value": len(ms) * share}
                    self.new.append(r)
                    self.series.append({"connection_id": r["connection_id"], "series": key, "service": service, "name": name, "type": "histogram_delta" if name in LATENCY else "delta", "unit": like["unit"], "labels": r["attributes"]})

    def _share(self, service: str, name: str, old: list[dict], spans: int) -> int:
        """Many companies store only a part of their traces, but count every request."""
        counted = 0.0
        for g in {(r["connection_id"], r["series"]) for r in old}:
            v = [(r["detail"] or {}).get("count", 0) if name in LATENCY else r["value"] or 0 for r in sorted(old, key=lambda r: r["ts"]) if (r["connection_id"], r["series"]) == g]
            delta = next(r["type"] for r in old if (r["connection_id"], r["series"]) == g).endswith("delta")
            counted += sum(v) if delta else max(0, v[-1] - self.before.get(g, v[0]))
        return max(1, round(counted / spans)) if spans else 1

    def _health(self) -> None:
        """Health readings over the whole time: working before, and not working while the service is down."""
        like = self.rows[0]
        at, start, end = self.window
        while at < end:
            self.new.append(_record(like, "metric", self.target.name, at) | {"name": "up", "series": "rehearsal up", "value": 0.0 if self.kind == "down" and at >= start else 1.0})
            at += timedelta(seconds=READING_S)
        self.series.append({"connection_id": like["connection_id"], "series": "rehearsal up", "service": self.target.name, "name": "up", "type": "gauge", "unit": "1", "labels": {}})


def _record(like: dict, kind: str, service: str, at: datetime) -> dict:
    return {"connection_id": like["connection_id"], "kind": kind, "service": service, "ts": at, "trace_id": None, "span_id": None, "parent_span_id": None, "name": "", "body": "", "severity": None, "status": None,
            "value": None, "duration_ms": None, "series": None, "detail": None, "attributes": {}, "issues": []}


def own_traces(spans: list[dict], target: Target, known: dict[str, str]) -> list[dict]:
    """The steps that a hidden service would send itself: one below every call to it, a little shorter than the call."""
    out = []
    for s in spans:
        if s["kind_"] in CALL and not database(s) and known.get(address(s), address(s)) == target.name and s["duration_ms"] is not None:
            ms = s["duration_ms"]
            code = next((s["attributes"][k] for k in CODES if k in s["attributes"]), 200)
            out.append(_record(s, "span", target.name, s["ts"] + timedelta(milliseconds=ms * 0.05)) | {
                "trace_id": s["trace_id"], "span_id": f"{(int(s['span_id'], 16) ^ 0x5EED5EED5EED5EED) or 1:016x}", "parent_span_id": s["span_id"], "name": s["name"], "status": "unset", "duration_ms": ms * 0.9,
                "attributes": {"span.kind": "server", "http.status_code": code}, "kind_": "server"})
    return out


def fixes_for(target: Target, kind: str) -> list[tuple[str, ...]]:
    """What could be missing, the smallest first."""
    if target.database:
        return [("connect",)] if kind == "down" else []
    if target.hidden:
        return [("traces",), ("traces", "names")] if kind == "down" else [("traces",)]
    return [("names",), ("health",), ("names", "health")] if kind == "down" else []


def verdict(target: Target, analysis: dict | None) -> tuple[str, dict | None]:
    """found: AEGIS names the right service, alone. unclear: it names none, or several. wrong: it names another one."""
    causes = [c for p in (analysis or {}).get("problems", ()) for c in p["causes"]]
    if not causes:
        return "unclear", None
    names = [c["service"] for c in causes]
    if target.name in names:
        return ("found" if set(names) == {target.name} else "unclear"), causes[names.index(target.name)]
    return "wrong", causes[0]
