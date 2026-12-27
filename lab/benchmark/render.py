"""Turns a benchmark scenario into the logs, metrics and traces that such services would send, as OTLP/JSON requests. Standard library only.

The same scenario always gives exactly the same data; only the start of the incident is chosen by the caller. The shape follows what the real
test shop sends. All of it is synthetic."""
import hashlib
import json
import random

from scenario import is_db, walk

BOUNDS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5)
READ_EVERY, TIMEOUT, HOP = 10, 5000, 1.0  # metrics every 10 s; a caller waits at most 5 s; 1 ms for the network
BATCH = 1500
LEVELS = {"INFO": 9, "WARNING": 13, "ERROR": 17, "CRITICAL": 21}


def kv(d: dict) -> list:
    return [{"key": k, "value": {"boolValue": v} if isinstance(v, bool) else {"intValue": str(v)} if isinstance(v, int) else {"doubleValue": v} if isinstance(v, float) else {"stringValue": v}} for k, v in d.items()]


class Render:
    def __init__(self, s: dict, start_ns: int, environment: str):
        self.s, self.start, self.env = s, start_ns, environment
        self.rnd = random.Random("aegis-benchmark:" + s["id"])
        self.spans, self.logs, self.answers, self.hits, self.count = [], [], [], {}, 0

    # ---------- helpers ----------
    def ns(self, ms: float) -> str:
        return str(self.start + int(ms * 1_000_000))

    def new_id(self, size: int) -> str:
        self.count += 1
        return hashlib.sha256(f"{self.s['id']}|{self.count}".encode()).hexdigest()[:size]

    def fault(self, service: str, t_ms: float, *kinds: str, route: str | None = None) -> dict | None:
        return next((f for f in self.s["faults"] if f["service"] == service and f["kind"] in kinds and f["from_s"] * 1000 <= t_ms < f["to_s"] * 1000 and f.get("route") in (None, route)), None)

    def hit(self, f: dict) -> bool:
        """The wanted share of requests, evenly spread."""
        n = self.hits[id(f)] = self.hits.get(id(f), 0) + 1
        share = f.get("share", 1)
        return int(n * share + 1e-9) > int((n - 1) * share + 1e-9)

    def lost(self, service: str, data: str, t_ms: float) -> bool:
        return any(g["service"] == service and g["data"] == data and g["from_s"] * 1000 <= t_ms < g["to_s"] * 1000 for g in self.s["gaps"])

    def span(self, service, trace, parent, name, kind, t0, t1, error, attrs, sid):
        self.spans.append((t1, service, {"traceId": trace, "spanId": sid, **({"parentSpanId": parent} if parent else {}), "name": name, "kind": kind,
                           "startTimeUnixNano": self.ns(t0), "endTimeUnixNano": self.ns(t1), "attributes": kv(attrs), "status": {"code": 2, "message": error} if error else {}}))

    def say(self, service, t, level, text, trace=None, sid=None, attrs=None):
        self.logs.append((t, service, {"timeUnixNano": self.ns(t), "severityNumber": LEVELS[level], "severityText": level, "body": {"stringValue": text}, "attributes": kv(attrs or {}), **({"traceId": trace, "spanId": sid} if trace else {})}))

    # ---------- one request ----------
    def serve(self, service, tree, path, t, trace, parent, refused):
        """One service answers. Returns (time in ms, status code)."""
        sid, own = self.new_id(16), self.s["own_ms"][service] * self.rnd.uniform(0.8, 1.3)
        if self.rnd.random() < self.s["noise"].get("slow_requests", 0):
            own *= 3
        if (f := self.fault(service, t, "slow", route=path)) and self.hit(f):
            own += f["extra_ms"] * self.rnd.uniform(0.9, 1.1)
        if (f := self.fault(service, t, "cpu")) and f.get("extra_ms"):
            own += f["extra_ms"] * self.rnd.uniform(0.6, 1.4)
        if parent is None:
            self.say(service, t + 0.1, "INFO", f"request received for {path}", trace, sid)
        now, status, error, attrs = t + own / 2, 200, None, {}
        for name, below in tree.items():
            took, code, why = self.ask(service, name, below, path, now, trace, sid, refused)
            now += took
            if why:  # an exception that nobody handles
                status, error, attrs = 500, why, {"exception.type": why.split(":")[0], "exception.message": why.split(": ", 1)[-1]}
                break
            if code >= 400:
                status = 502 if code >= 500 else code
                if code >= 500:
                    self.say(service, now, "ERROR", f"{name} answered {code}", trace, sid)
                break
        now += own / 2
        if status == 200 and refused and not tree:
            status = 402
            self.say(service, now, "WARNING", "request refused by a business rule", trace, sid)
        if status == 200 and (f := self.fault(service, t, "errors", route=path)) and self.hit(f):
            status, error, attrs = 500, "RuntimeError: internal state is inconsistent", {"exception.type": "RuntimeError", "exception.message": "internal state is inconsistent"}
            self.say(service, now, "CRITICAL", "request could not be completed", trace, sid, attrs)
        if status >= 500 and not error:
            error = f"answered {status}"
        self.span(service, trace, parent, f"POST {path}", 2, t, now, error, {"http.method": "POST", "http.route": path, "http.url": f"http://{service}:8080{path}", "http.status_code": status, **attrs}, sid)
        self.answers.append((now, service, path, status, now - t))
        return now - t, status

    def ask(self, caller, name, below, path, t, trace, parent, refused):
        """The caller's side of a call. Returns (time in ms, status code, exception or None)."""
        sid = self.new_id(16)
        if is_db(name):
            took, why = self.s["own_ms"][name] * self.rnd.uniform(0.7, 1.6), None
            if self.fault(name, t, "down"):
                took, why = 2000.0, "OperationalError: consuming input failed: server closed the connection unexpectedly"
            elif (f := self.fault(name, t, "errors", route=path)) and self.hit(f):
                why = "OperationalError: query failed: could not write to file: no space left on device"
            elif (f := self.fault(name, t, "slow", route=path)) and self.hit(f):
                took += f["extra_ms"] * self.rnd.uniform(0.9, 1.1)
            self.span(caller, trace, parent, "query", 3, t, t + took, why, {"db.system.name": name[3:], **({"exception.type": "OperationalError"} if why else {})}, sid)
            return took, 200, why
        attrs = {"http.method": "POST", "http.url": f"http://{name}:8080{path}"}
        if self.fault(name, t, "down"):
            why = "ConnectError: [Errno -2] Name or service not known"
            self.span(caller, trace, parent, "POST", 3, t, t + 4, why, {**attrs, "exception.type": "ConnectError"}, sid)
            return 4.0, 0, why
        took, code = self.serve(name, below, path, t + HOP, trace, sid, refused)
        took += 2 * HOP
        if took > TIMEOUT:
            self.span(caller, trace, parent, "POST", 3, t, t + TIMEOUT, "ReadTimeout", {**attrs, "exception.type": "ReadTimeout"}, sid)
            return float(TIMEOUT), 0, "ReadTimeout: no answer in time"
        self.span(caller, trace, parent, "POST", 3, t, t + took, f"answered {code}" if code >= 400 else None, {**attrs, "http.status_code": code}, sid)
        return took, code, None

    # ---------- everything ----------
    def requests(self):
        for path, r in self.s["routes"].items():
            (entry, tree), = r["tree"].items()
            t, step = -self.s["before_s"] * 1000 + self.rnd.uniform(0, r["every_s"] * 1000), r["every_s"] * 1000
            while t < self.s["incident_s"] * 1000:
                refused = self.rnd.random() < self.s["noise"].get("client_errors", 0)
                trace = self.new_id(32)
                if not self.fault(entry, t, "down"):
                    self.serve(entry, tree, path, t, trace, None, refused)
                if self.rnd.random() < self.s["noise"].get("warnings", 0):
                    self.say(self.rnd.choice(self.services), t, "WARNING", self.rnd.choice(("cache entry expired early", "configuration value is deprecated", "retry succeeded after 1 attempt")))
                t += step * self.rnd.uniform(0.7, 1.3)

    def metrics(self):
        out, meta = [], {n: (self.rnd.uniform(0.01, 0.06), self.rnd.uniform(0.25, 0.5), self.rnd.uniform(0, READ_EVERY)) for n in self.services}
        begin = -self.s["before_s"] * 1000
        for n in self.services:
            quiet_cpu, quiet_memory, offset = meta[n]
            mine, counts, hist, cpu, k = sorted(a for a in self.answers if a[1] == n), {}, {}, 0.0, 0
            t = begin + offset * 1000
            while t < self.s["incident_s"] * 1000:
                while k < len(mine) and mine[k][0] <= t:
                    _, _, path, status, took = mine[k]
                    counts[path, status] = counts.get((path, status), 0) + 1
                    h = hist.setdefault(path, [[0] * (len(BOUNDS) + 1), 0.0])
                    h[0][next((i for i, b in enumerate(BOUNDS) if took / 1000 <= b), len(BOUNDS))] += 1
                    h[1] += took / 1000
                    k += 1
                down, c, m = self.fault(n, t, "down"), self.fault(n, t, "cpu"), self.fault(n, t, "memory")
                cpu += (c["level"] if c else quiet_cpu) * READ_EVERY * self.rnd.uniform(0.9, 1.1)
                point = lambda v, labels=None: {"timeUnixNano": self.ns(t), "asDouble": v, "attributes": kv(labels or {})}
                total = lambda points: {"aggregationTemporality": 2, "isMonotonic": True, "dataPoints": [{**p, "startTimeUnixNano": self.ns(begin)} for p in points]}
                found = [{"name": "up", "gauge": {"dataPoints": [point(0.0 if down else 1.0)]}}]
                if not down:
                    found += [{"name": "process_cpu_seconds_total", "sum": total([point(round(cpu, 4))])},
                              {"name": "process_memory_utilization_ratio", "gauge": {"dataPoints": [point(round((m["level"] if m else quiet_memory) * self.rnd.uniform(0.99, 1.01), 4))]}}]
                    if counts:
                        found += [{"name": "http_requests_total", "sum": total([point(float(v), {"method": "POST", "route": p, "status_code": str(c_)}) for (p, c_), v in sorted(counts.items())])},
                                  {"name": "http_request_duration_seconds", "histogram": {"aggregationTemporality": 2, "dataPoints": [
                                      {"timeUnixNano": self.ns(t), "startTimeUnixNano": self.ns(begin), "attributes": kv({"method": "POST", "route": p}), "count": str(sum(b)), "sum": round(total_, 6), "explicitBounds": list(BOUNDS), "bucketCounts": [str(x) for x in b]}
                                      for p, (b, total_) in sorted(hist.items())]}}]
                out += [(t, n, f) for f in found]
                t += READ_EVERY * 1000
        return out

    def pack(self, rows, data, outer, scope, inner):
        """Groups the records by service and splits them into requests of a size that AEGIS accepts."""
        rows = sorted((r for r in rows if not self.lost(r[1], data, r[0])), key=lambda r: (r[0], r[1]))
        out = []
        for i in range(0, len(rows), BATCH):
            by = {}
            for _, service, rec in rows[i:i + BATCH]:
                by.setdefault(service, []).append(rec)
            out.append({outer: [{"resource": {"attributes": kv({"service.name": n, "deployment.environment.name": self.env})}, scope: [{"scope": {"name": "benchmark"}, inner: recs}]} for n, recs in sorted(by.items())]})
        return out

    def run(self) -> dict:
        self.services = sorted({n for r in self.s["routes"].values() for n, _ in walk(r["tree"]) if not is_db(n)})
        self.requests()
        return {"traces": self.pack(self.spans, "traces", "resourceSpans", "scopeSpans", "spans"), "logs": self.pack(self.logs, "logs", "resourceLogs", "scopeLogs", "logRecords"),
                "metrics": self.pack(self.metrics(), "metrics", "resourceMetrics", "scopeMetrics", "metrics")}


def render(scenario: dict, incident_start_ns: int, environment: str = "benchmark") -> dict:
    return Render(scenario, incident_start_ns, environment).run()


def fingerprint(scenario: dict) -> str:
    """Checksum of the rendered data, for one fixed start time."""
    return hashlib.sha256(json.dumps(render(scenario, 1_800_000_000_000_000_000), sort_keys=True, separators=(",", ":")).encode()).hexdigest()
