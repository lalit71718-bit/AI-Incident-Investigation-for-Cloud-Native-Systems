"""Checks a saved snapshot against the stored records. Everything is counted again here, in plain Python from the raw rows, without any code or
query of AEGIS. Reads only. Needs psycopg.

It returns how many values were compared and every difference that was found."""
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime
from statistics import median

import psycopg
from psycopg.rows import dict_row

REQUESTS = ("http_requests_total", "http_server_requests_total")
UUID, WORD = re.compile(r"\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b"), re.compile(r"\b\w*\d\w*\b")


def sha(x) -> str:
    return hashlib.sha256(",".join(map(str, x)).encode()).hexdigest()


def part(values, p):
    """The p-th part of the sorted values, with a straight line between two of them."""
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    k = (len(v) - 1) * p
    return v[int(k)] + (v[min(int(k) + 1, len(v) - 1)] - v[int(k)]) * (k - int(k))


class Check:
    def __init__(self, url: str, content: dict, sha256: str, org: str):
        self.c, self.org, self.n, self.wrong = content, org, 0, []
        w = {k: (datetime.fromisoformat(v["start"]), datetime.fromisoformat(v["end"])) for k, v in content["scope"]["windows"].items()}
        self.windows, self.rules = w, content["settings"]["scoring"]
        with psycopg.connect(url, row_factory=dict_row) as conn:
            conn.read_only = True
            read = content["scope"]["readAt"]
            self.rows = conn.execute("""SELECT id, org_id::text, connection_id::text, environment, data_class, kind, service, ts, received_at, trace_id, span_id, parent_span_id, name, body, severity, status, value, duration_ms, series, attributes,
                                               encode(sha256(convert_to(raw::text, 'UTF8')), 'hex') AS sha, (SELECT type FROM telemetry_series s WHERE s.connection_id=r.connection_id AND s.series=r.series AND s.org_id=r.org_id) AS type
                                        FROM telemetry_records r WHERE environment=%s AND data_class=%s AND org_id=%s AND ts >= %s AND ts < %s AND received_at <= %s ORDER BY id""",
                                     (content["scope"]["environment"], content["scope"]["source"], org, w["earlier"][0], w["incident"][1], read)).fetchall()
            saved = conn.execute("SELECT s.content, s.sha256 FROM investigation_snapshots s WHERE s.investigation_id=%s", (content["investigationId"],)).fetchone()
        self.same("company", content["companyId"], org)
        self.same("checksum of the snapshot", hashlib.sha256(saved["content"].encode()).hexdigest(), saved["sha256"])
        self.same("checksum that was shown", sha256, saved["sha256"])
        self.same("content that was shown", json.loads(saved["content"]), content)
        self.same("records read", content["scope"]["records"], len(self.rows))
        self.by = {r["id"]: r for r in self.rows}

    def same(self, what, shown, counted):
        self.n += 1
        ok = abs(shown - counted) <= 1e-6 * max(1, abs(counted)) + 1e-3 if isinstance(shown, float) and isinstance(counted, (int, float)) else shown == counted
        if not ok:
            self.wrong.append(f"{what}: saved {str(shown)[:80]}, counted {str(counted)[:80]}")

    def window(self, t):
        return next(k for k in ("earlier", "lead", "incident") if self.windows[k][0] <= t < self.windows[k][1])

    def run(self) -> dict:
        self.originals()
        self.coverage()
        self.logs()
        self.counters()
        self.readings()
        self.traces()
        self.points()
        return {"checked": self.n, "wrong": self.wrong}

    def originals(self):
        for x in self.c["evidence"]:
            if x["id"][0] == "R":
                r = self.by.get(x["recordId"])
                self.same(f"{x['id']} is a record of this company and window", bool(r), True)
                if r:
                    self.same(f"{x['id']} record", (x["connectionId"], x["kind"], x["service"], datetime.fromisoformat(x["time"]), x["sha256"], x.get("value"), x.get("durationMs"), x.get("traceId"), x.get("spanId")),
                              (r["connection_id"], r["kind"], r["service"], r["ts"], r["sha"], r["value"], r["duration_ms"], r["trace_id"], r["span_id"]))
            else:
                ids = [r["id"] for r in self.rows if r["kind"] == "span" and r["trace_id"] == x["traceId"]]
                self.same(f"{x['id']} trace", (x["ref"]["records"], x["ref"]["sha256"]), (len(ids), sha(ids)))

    def coverage(self):
        n = defaultdict(int)
        for r in self.rows:
            n[r["service"], {"log": "logs", "metric": "metrics", "span": "traces"}[r["kind"]], self.window(r["ts"])] += 1
        for x in self.c["coverage"]:
            self.same(f"{x['id']} records", x["records"], n[x["service"], x["signal"], x["window"]])

    def logs(self):
        groups = defaultdict(list)
        for r in self.rows:
            if r["kind"] == "log" and r["severity"] in ("ERROR", "CRITICAL"):
                groups[r["service"], self.window(r["ts"]), WORD.sub("#", UUID.sub("#", (r["body"] or "")[:500]))].append(r["id"])
        for x in self.c["logPatterns"]:
            ids = groups[x["service"], x["window"], x["pattern"]]
            self.same(f"{x['id']} error lines", (x["count"], x["ref"]["sha256"]), (len(ids), sha(ids)))

    def series(self):
        out = defaultdict(list)
        for r in sorted((r for r in self.rows if r["kind"] == "metric"), key=lambda r: (r["ts"], r["id"])):
            out[r["connection_id"], r["series"]].append(r)
        return out.values()

    def counters(self):
        begin, n, spans = {}, defaultdict(float), defaultdict(lambda: [0, 0, 0])
        for g in self.series():
            k = g[0]["service"], g[0]["name"]
            begin[k] = min(begin.get(k, g[0]["ts"]), g[0]["ts"])
        for g in self.series():
            if g[0]["name"] == REQUESTS[0] and g[0]["type"] == "counter":
                code, before = str(g[0]["attributes"].get("status") or g[0]["attributes"].get("code") or g[0]["attributes"].get("status_code") or g[0]["attributes"].get("http.status_code") or ""), None
                for r in g:
                    up = r["value"] - before if before is not None and r["value"] >= before else r["value"] if before is not None or r["ts"] > begin[r["service"], r["name"]] else 0
                    before = r["value"]
                    for c in ("", code[:1] if len(code) == 3 else "-"):
                        n[r["service"], self.window(r["ts"]), c] += up
        for r in self.rows:
            if r["kind"] == "span" and r["attributes"].get("span.kind") in ("server", "consumer"):
                x, code = spans[r["service"], self.window(r["ts"])], self.code(r)
                x[0] += 1
                x[1] += self.failed(r)
                x[2] += code.startswith("4")
        for x in self.c["requests"]:
            k = x["service"], x["window"]
            if x["countedBy"] == "span":
                self.same(f"{x['id']} requests", [x["requests"], x["serverErrors"], x["clientErrors"]], spans[k])
            elif x["countedBy"] == "counter":
                for field, c in (("requests", ""), ("serverErrors", "5"), ("clientErrors", "4")):
                    self.same(f"{x['id']} {field}", float(x[field]), n[(*k, c)])

    def readings(self):
        out = defaultdict(list)
        for g in self.series():
            labels, before = tuple(sorted((str(k), str(v)) for k, v in g[0]["attributes"].items())), None
            for r in g:
                v, ids = r["value"], (r["id"],)
                if r["type"] == "counter" and v is not None:
                    p, before = before, r
                    if p is None or r["ts"] <= p["ts"]:
                        continue
                    v, ids = (v - p["value"] if v >= p["value"] else v) / (r["ts"] - p["ts"]).total_seconds(), (p["id"], r["id"])
                out[r["service"], r["name"], labels, self.window(r["ts"])].append((v, ids))
        for x in self.c["readings"]:
            g = out[x["service"], x["metric"], tuple(sorted(x["labels"].items())), x["window"]]
            v, ids = [a for a, _ in g], sorted({i for _, b in g for i in b})
            self.same(f"{x['id']} readings", (x["readings"], x["ref"]["sha256"]), (len(v), sha(ids)))
            for field, f in (("median", median), ("lowest", min), ("highest", max)):
                self.same(f"{x['id']} {field}", float(x[field]), float(f(v)) if v else None)

    # ---------- traces ----------
    @staticmethod
    def code(r) -> str:
        return str(r["attributes"].get("http.response.status_code") or r["attributes"].get("http.status_code") or "")

    def failed(self, r) -> bool:
        c = self.code(r)
        return not (len(c) == 3 and c[0] == "4") and (r["status"] == "error" or len(c) == 3 and c[0] == "5")

    def slower(self, now, before) -> bool:
        s = self.rules
        return now is not None and before is not None and (now >= before * s["slow_times"] and now >= before + s["slow_ms"] or now >= before * s["very_slow_times"] and now >= before + s["very_slow_ms"])

    def traces(self):
        known, steps = {r["service"] for r in self.rows}, {}
        for r in self.rows:
            if r["kind"] == "span":
                steps.setdefault((r["trace_id"], r["span_id"]), r)
        below, whole = defaultdict(list), defaultdict(list)
        for (t, _), r in steps.items():
            whole[t].append(r)
            r["win"], r["bad"], r["up"] = self.window(r["ts"]), self.failed(r), steps.get((t, r["parent_span_id"]))
            if r["up"]:
                below[r["up"]["id"]].append(r)
        for r in steps.values():
            a, kind = r["attributes"], r["attributes"].get("span.kind")
            db, peer = a.get("db.system.name") or a.get("db.system"), a.get("peer.service") or a.get("server.address") or (re.match(r"[a-z]+://([^/:?#@]+)", a.get("url.full") or a.get("http.url") or "") or [None, None])[1]
            target = None if kind not in ("client", "producer") else f"db:{db}" if db else peer if peer in known else peer.split(".")[0] if peer and peer.split(".")[0] in known else None
            r["owner"] = target if target and target != r["service"] and not any(x["service"] != r["service"] for x in below[r["id"]]) else r["service"]
            r["entry"] = kind in ("server", "consumer") or r["owner"] != r["service"]
        usual, entries = defaultdict(list), defaultdict(list)
        what = lambda r: (r["owner"], r["service"], r["name"], r["attributes"].get("span.kind"))
        for r in steps.values():
            if r["win"] == "earlier" and not r["bad"]:
                usual[what(r)].append(r["duration_ms"])
        normal = {k: part(v, 0.95) for k, v in usual.items() if len(v) >= self.rules["requests"]}
        for r in steps.values():
            r["long"] = self.slower(r["duration_ms"], normal.get(what(r)))
            if r["entry"]:
                entries[r["owner"], r["owner"] != r["service"], r["win"]].append(r)
        slow = set()
        for (o, c, w), now in entries.items():
            old = entries.get((o, c, "earlier"), [])
            if w == "incident" and len(old) >= self.rules["requests"]:
                p, q, many = part([r["duration_ms"] for r in now], 0.95), part([r["duration_ms"] for r in old], 0.95), sum(r["long"] for r in now)
                if len(now) >= self.rules["requests"] and self.slower(p, q) or o.startswith("db:") and many >= self.rules["database_calls"] and many * len(old) >= self.rules["error_times"] * sum(r["long"] for r in old) * len(now):
                    slow.add(o)
        for r in steps.values():
            r["slow"] = r["long"] and r["owner"] in slow
        for x in self.c["steps"]:
            g = entries.get((x["of"], x["seenBy"] == "callers", x["window"]), [])
            self.same(f"{x['id']} steps", (x["total"], x["failed"], x["slow"], x["sha256"]), (len(g), sum(r["bad"] for r in g), sum(r["slow"] for r in g), sha(sorted(r["id"] for r in g))))
            if g and x["p95Ms"] is not None:
                self.same(f"{x['id']} 95th percentile", float(x["p95Ms"]), float(part([r["duration_ms"] for r in g], 0.95)))
        groups, chains, counts = defaultdict(list), defaultdict(set), defaultdict(lambda: [0, 0, 0])
        for t, g in whole.items():
            n = counts[self.window(min(r["ts"] for r in g))]
            n[0] += 1
            n[1] += any(r["bad"] for r in g)
            n[2] += any(r["parent_span_id"] and not r["up"] for r in g)
            if min(r["ts"] for r in g) < self.windows["incident"][0] or not any(r["bad"] or r["slow"] for r in g):
                continue
            inner = lambda r: any(b["bad"] or inner(b) for b in below[r["id"]])
            groups[any(r["bad"] for r in g), any(r["slow"] for r in g), tuple(sorted({r["owner"] for r in g if r["bad"] and not inner(r)}))].append(t)
            for r in g:
                if r["bad"] or r["slow"]:
                    path, above = [r["owner"]], r["up"]
                    while above and len(path) <= 8:
                        path += [above["owner"]] if above["owner"] != path[-1] else []
                        if len(path) > 1 and (above["bad"] or above["slow"]):
                            chains[tuple(path)].add(t)
                        above = above["up"]
        saved = defaultdict(int)
        for x in self.c["tracePatterns"]:
            saved[x["failed"], x["slow"], tuple(sorted(x["origins"]))] += x["requests"]
            self.same(f"{x['id']} examples", set(x["examples"]) <= set(groups[x["failed"], x["slow"], tuple(sorted(x["origins"]))]), True)
        if not self.c["leftOut"].get("tracePatterns"):
            self.same("failed and slow requests by the place where they start", dict(saved), {k: len(v) for k, v in groups.items() if v})
        for x in self.c["traceChains"]:
            t = sorted(chains[tuple(x["path"])])
            self.same(f"{x['id']} requests", (x["requests"], x["sha256"]), (len(t), sha(t)))
        calls = defaultdict(list)
        for r in steps.values():
            if r["up"] and r["up"]["service"] != r["service"]:
                calls[r["up"]["service"], r["service"], r["win"], True].append(r)
            if r["owner"] != r["service"]:
                calls[r["service"], r["owner"], r["win"], False].append(r)
        for x in self.c["calls"]:
            g = calls[x["caller"], x["target"], x["window"], x["targetSentData"]]
            self.same(f"{x['id']} calls", (x["calls"], x["failed"], x["requests"], x["sha256"]), (len(g), sum(r["bad"] for r in g), len({r["trace_id"] for r in g}), sha(sorted(r["id"] for r in g))))
        for x in self.c["traces"]:
            if "stored" in x:
                self.same(f"{x['id']} traces", [x["stored"], x["failed"], x["incomplete"]], counts[x["window"]])

    def points(self):
        for x in self.c["points"]:
            self.same(f"{x['id']} sum of the points", abs(x["points"] - min(100, max(0, sum(x["parts"].values())))) <= 0.4, True)


def check(url: str, content: dict, sha256: str, org: str) -> dict:
    return Check(url, content, sha256, org).run()
