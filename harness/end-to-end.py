"""The whole way through a running AEGIS, over its normal API only: telemetry arrives, a problem is reported and investigated, and a person decides.
Synthetic data, new companies, no Gemini. Only for a test server and a test database.

Usage: AEGIS_SNAPSHOT_MAX_MB=3 for the server, then: python harness/end-to-end.py API_URL DATABASE_URL
The database is only read, to count the saved evidence again (lab/benchmark/proof.py)."""
import copy
import gzip
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lab" / "benchmark"))
from aegis import Company  # noqa: E402
from proof import check as recount  # noqa: E402
from render import render  # noqa: E402
from unseen import send  # noqa: E402

API, DB = sys.argv[1:3]
KNOWN = {s["id"]: s for s in json.loads((ROOT / "lab/benchmark/scenarios.json").read_text(encoding="utf-8"))["scenarios"]}
S, NOW, failed, count = timedelta(seconds=1), datetime.now(timezone.utc).replace(microsecond=0), 0, 0


def check(what, ok, seen=""):
    global failed, count
    count += 1
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}{f'  ({str(seen)[:300]})' if seen != '' and not ok else ''}", flush=True)


class Person:
    """Somebody who is invited into a company with one role."""

    def __init__(self, owner: Company, n: int, role: str):
        self.web = httpx.Client(base_url=API, trust_env=False, timeout=60, headers={"x-forwarded-for": f"10.8.0.{n}"})
        mail = f"{role}-{owner.org[:8]}@example.com"
        assert self.web.post("/api/auth/signup", json={"name": role, "email": mail, "password": "end-to-end-check-9!"}).status_code < 300
        token = owner.call("/api/orgs/invitations", {"email": mail, "role": role})["token"]
        assert self.web.post("/api/invitations/accept", json={"token": token}).status_code < 300


def feed(c, scenario, start, change=lambda signal, body: body):
    for signal, bodies in render(scenario, int(start.timestamp()) * 1_000_000_000, c.environment).items():
        for b in bodies:
            if b := change(signal, b):
                send(c, signal, b)


def report(c, start, seconds, title="orders fail"):
    return c.call("/api/incidents", {"title": title, "alerts": "shop: customers report a problem", "telemetryScope": {"start": start.isoformat(), "end": (start + seconds * S).isoformat(), "environment": c.environment, "source": "synthetic"}})["incident"]["id"]


def look(c, iid):
    return c.web.post("/api/investigate", json={"incidentId": iid})


def shot(c, iid, run):
    return c.call(f"/api/incidents/{iid}/runs/{run}")


def link(p, x, y, action, revision, **more):
    return p.web.post(f"/api/incidents/{x}/related/{y}", json={"action": action, "revision": revision} | more)


def suggestion(c, x, y, part="suggestions"):
    return next((s for s in c.call(f"/api/incidents/{x}/related")[part] if s["incident"]["id"] == y), None)


a, b = Company(API, 1, "staging"), Company(API, 2, "staging")

print("\n--- 1. From telemetry to a decision")
at = {"S10": NOW - 40 * 60 * S, "S03": NOW - 120 * 60 * S, "S05": NOW - 200 * 60 * S}
for n, t in at.items():
    feed(a, KNOWN[n], t)
main = report(a, at["S10"], 720, "Checkout fails")
r = look(a, main).json()
x, saved = r["analysis"], shot(a, main, r["investigationId"])
c = saved["snapshot"]["content"]
cause = x["problems"][0]["causes"][0]
check("the cause is payment-service, errors, as a hypothesis", (cause["service"], cause["failure"], cause["level"]) == ("payment-service", "errors", "hypothesis"), cause)
check("direct and indirect impact", {(i["service"], i["label"]) for i in cause["impact"]} >= {("order-service", "direct"), ("api-gateway", "indirect")}, cause["impact"])
back = x["timeline"]["recovery"]
check("recovery is seen 120 seconds after the start, at most two readings off", back["status"] == "recovered" and abs(back["secondsAfterStart"] - 120) <= 30, back)
times = [e["at"] for e in x["timeline"]["events"] if e.get("at")]
check("the timeline is in order and every entry has evidence", len(times) >= 4 and times == sorted(times) and all(e["evidence"] for e in x["timeline"]["events"]), times)
edges = {(d.get("caller") or d.get("from"), d.get("target") or d.get("to")) for d in x["dependencies"]}
check("the service map is the real shop", edges == {("api-gateway", "order-service"), ("order-service", "inventory-service"), ("order-service", "payment-service"), ("inventory-service", "db:postgresql")}, edges)
proof = recount(DB, c, saved["snapshot"]["sha256"], a.org)
check(f"all saved evidence counted again: {proof['checked']} comparisons", not proof["wrong"], proof["wrong"])
audit = a.web.get(f"/api/audit/export?incidentId={main}").text
check("the checksum is shown as correct and is in the audit log", saved["snapshot"]["checksumOk"] and saved["snapshot"]["sha256"] in audit)
check("no Gemini request", r.get("mode") != "gemini" and "gemini" not in json.dumps(x).lower(), r.get("mode"))
say = lambda p, iid, action, **k: p.web.post("/api/decisions", json={"incidentId": iid, "action": action} | k)
d = say(a, main, "confirm", hypothesisIndex=0)
check("an engineer confirms the named cause", d.status_code == 200 and d.json()["state"] == "confirmed", d.text)
check("the decision is in the audit log with its person", "Diagnosis confirmed" in a.web.get(f"/api/audit/export?incidentId={main}").text)
again = look(a, main).json()
check("a second run has the same answer and keeps the first run", again["analysis"] == x and len(a.call(f"/api/incidents/{main}/runs")["runs"]) == 2 and shot(a, main, r["investigationId"])["snapshot"] == saved["snapshot"])

print("\n--- 2. Related incidents")
first, twin, other = report(a, at["S03"], 300), report(a, at["S03"] + 20 * S, 280), report(a, at["S05"], 300)
for i in (first, twin, other):
    assert look(a, i).status_code == 200
kind = lambda i, j: a.call(f"/api/incidents/{i}/related/{j}")["relation"]
check("one event reported twice is a duplicate", kind(first, twin) == "duplicate", kind(first, twin))
check("the same cause at another time is a shared cause", kind(first, main) == "shared cause", kind(first, main))
check("another cause is unrelated", kind(first, other) == "unrelated", kind(first, other))


def otlp_shop(start, broken, base):
    """gate > order > payment. Payment fails, or is only slow, with the same error lines both times."""
    ns = lambda t: str(int(t.timestamp() * 1e6) * 1000)
    attr = lambda **k: [{"key": n.replace("__", "."), "value": {"intValue": str(v)} if isinstance(v, int) else {"stringValue": v}} for n, v in k.items()]
    res = lambda s: {"attributes": attr(service__name=s, deployment__environment__name=a.environment)}
    spans, logs = {s: [] for s in ("gate", "order", "payment")}, []
    for i in range(300):
        hit, t = i >= 200, start + ((i - 200) * 4 if i >= 200 else i * 4 - 1500) * S
        for k, s in enumerate(spans):
            ms = (900 if hit and not broken else 20) - k
            spans[s].append({"traceId": f"{base + i:032x}", "spanId": f"{(base + i) * 3 + k + 1:016x}", "parentSpanId": f"{(base + i) * 3 + k:016x}" if k else "", "name": "GET /orders", "kind": 2, "startTimeUnixNano": ns(t + timedelta(milliseconds=k)),
                             "endTimeUnixNano": ns(t + timedelta(milliseconds=k + ms)), "attributes": attr(http__status_code=500 if hit and broken else 200), "status": {"code": 2} if hit and broken else {}})
    for i in range(30):
        logs.append({"timeUnixNano": ns(start + i * 10 * S), "severityNumber": 17, "severityText": "ERROR", "body": {"stringValue": f"card service did not answer order {i}"}})
    send(a, "traces", {"resourceSpans": [{"resource": res(s), "scopeSpans": [{"spans": v}]} for s, v in spans.items()]})
    send(a, "logs", {"resourceLogs": [{"resource": res("payment"), "scopeLogs": [{"logRecords": logs}]}]})


early, late = NOW - 330 * 60 * S, NOW - 400 * 60 * S
otlp_shop(early, True, 10_000)
otlp_shop(late, False, 20_000)
one, two = report(a, early, 600), report(a, late, 600)
for i in (one, two):
    assert look(a, i).status_code == 200
check("the same service with another failure and the same error lines is similar", kind(one, two) == "similar", a.call(f"/api/incidents/{one}/related/{two}"))
roles = {n: Person(a, k, n) for k, n in enumerate(("admin", "manager", "sre", "developer", "auditor"), 1)}
s = suggestion(a, first, twin)
check("the duplicate is suggested, with its reasons", bool(s) and s["type"] == "duplicate" and len(s["same"]) >= 2, s)
check("developer and auditor may read but not decide", all(p.web.get(f"/api/incidents/{first}/related").status_code == 200 and link(p, first, twin, "accept", s["revision"]).status_code == 403 for p in (roles["developer"], roles["auditor"])))
check("an SRE accepts", link(roles["sre"], first, twin, "accept", s["revision"]).status_code == 200)
listed = a.call(f"/api/incidents/{first}/related")
done = next(v for n in listed if isinstance(listed[n], list) for v in listed[n] if v["incident"]["id"] == twin)
check("a decision about an old state is refused", link(roles["manager"], first, twin, "reject", s["revision"]).status_code == 409)
check("a manager opens it again", link(roles["manager"], first, twin, "reopen", done["revision"]).status_code == 200)
s = suggestion(a, first, twin)
check("an admin rejects it", bool(s) and link(roles["admin"], first, twin, "reject", s["revision"], note="two reports, handled apart").status_code == 200)
look(a, first)
check("a rejected pair is not suggested again after a new run", suggestion(a, first, twin) is None and suggestion(a, first, twin, "rejected") is not None)
check("both incidents are still there and unchanged", {first, twin} <= {i["id"] for i in a.call("/api/investigate")["incidents"]})

print("\n--- 3. Companies and roles")
feed(b, KNOWN["S03"], at["S03"])
theirs = report(b, at["S03"], 300, "RIVAL-SECRET outage")
rr = look(b, theirs).json()
same = {(x["service"], x["signal"]) for x in rr["analysis"]["observed"]} == {(x["service"], x["signal"]) for x in shot(a, first, a.call(f"/api/incidents/{first}/runs")["runs"][0]["id"])["snapshot"]["content"]["result"]["analysis"]["observed"]}
check("the same faults in two companies give the same findings, each from its own records", same and rr["analysis"]["problems"])
paths = [f"/api/incidents/{theirs}/runs", f"/api/incidents/{theirs}/runs/{rr['investigationId']}", f"/api/incidents/{theirs}/related", f"/api/incidents/{first}/related/{theirs}", f"/api/incidents/{theirs}/related/{first}", f"/api/incidents/{first}/runs/{rr['investigationId']}"]
codes = [a.web.get(p).status_code for p in paths]
check("another company's incident, run, evidence and relations do not exist", codes == [404] * len(paths), codes)
check("nobody can investigate, decide or connect them", [look(a, theirs).status_code, say(a, theirs, "confirm").status_code, link(a, first, theirs, "accept", 1).status_code] == [404] * 3)
everything = "".join(a.web.get(p).text for p in ("/api/investigate", "/api/audit/export", f"/api/incidents/{first}/related", "/api/telemetry/overview", "/api/telemetry/snapshots"))
check("nothing of the other company in lists, audit log, relations or storage", "RIVAL-SECRET" not in everything and theirs not in everything and b.org not in everything)
check("the saved evidence of the other company comes only from its own records", recount(DB, shot(b, theirs, rr["investigationId"])["snapshot"]["content"], shot(b, theirs, rr["investigationId"])["snapshot"]["sha256"], b.org)["wrong"] == [])
nobody = httpx.Client(base_url=API, trust_env=False)
check("without a session nothing is readable", [nobody.get(p).status_code for p in paths[:3]] == [401] * 3)
check("an auditor cannot investigate, report or decide", [look(roles["auditor"], first).status_code, say(roles["auditor"], first, "confirm", hypothesisIndex=0).status_code] == [403, 403])

print("\n--- 4. Missing, late, incomplete, expired and damaged telemetry")
quiet = report(a, NOW - 600 * 60 * S, 300, "a time without telemetry")
q = look(a, quiet).json()
check("no telemetry: insufficient evidence, never healthy and never a cause", q["analysis"]["answer"] == "insufficient evidence" and not q["hypotheses"], q["analysis"]["answer"])
check("nothing can be confirmed there", say(a, quiet, "confirm", hypothesisIndex=0).status_code == 409)
feed(a, KNOWN["S03"], NOW - 600 * 60 * S)
old = shot(a, quiet, q["investigationId"])
check("late telemetry is counted, and the old run stays as it was", old["lateRecords"] and old["snapshot"]["content"]["result"]["analysis"]["answer"] == "insufficient evidence" and old["snapshot"]["checksumOk"], old["lateRecords"])
check("a new run uses it", look(a, quiet).json()["analysis"]["answer"] == "suspected cause")
d2 = Company(API, 3, "staging")


def lose(signal, body):
    """order-service sends no metrics, and one third of its spans are lost."""
    body = copy.deepcopy(body)
    for r in body.get("resourceMetrics", []) + body.get("resourceSpans", []):
        if any(k["key"] == "service.name" and k["value"]["stringValue"] == "order-service" for k in r["resource"]["attributes"]):
            for part in r.get("scopeMetrics", []):
                part["metrics"] = []
            for part in r.get("scopeSpans", []):
                part["spans"] = [x for x in part["spans"] if int(x["traceId"][:2], 16) % 3]
    return body


feed(d2, KNOWN["S03"], at["S03"], lose)
inc = look(d2, report(d2, at["S03"], 300)).json()
word = inc["analysis"]["problems"][0]["causes"][0]["confidence"] if inc["analysis"]["problems"] else None
cover = {(v["signal"], v["status"]) for v in shot(d2, inc["incident"]["id"] if "incident" in inc else d2.call("/api/investigate")["incidents"][0]["id"], inc["investigationId"])["snapshot"]["content"]["coverage"] if v["service"] == "order-service" and v["window"] == "incident"}
check("incomplete telemetry is named, and the confidence is not high", ("metrics", "missing") in cover and word != "high", (cover, word))
gone = look(a, report(a, NOW - 8 * 24 * 3600 * S, 300, "eight days ago"))
check("expired telemetry is refused with its reason and costs no result", gone.status_code == 409 and gone.json()["code"] == "telemetry_expired", gone.text)
raw = lambda data, **h: a.web.post("/api/otlp/v1/logs", content=data, headers={"authorization": f"Bearer {a.key}", "content-type": "application/json"} | h)
codes = [raw(b"{broken").status_code, raw(gzip.compress(b"{}" * 100)[:-9], **{"content-encoding": "gzip"}).status_code, raw(b"\xff\x00\x01", **{"content-type": "application/x-protobuf"}).status_code]
check("damaged requests are refused, never a server error", all(400 <= x < 500 for x in codes), codes)
good = {"timeUnixNano": str(int(NOW.timestamp()) * 10**9), "body": {"stringValue": "fine"}, "severityText": "INFO"}
half = raw(json.dumps({"resourceLogs": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "cart"}}]}, "scopeLogs": [{"logRecords": [good, 7, good | {"timeUnixNano": "never", "body": {"stringValue": "time unknown"}}]}]}]}).encode())
check("a damaged record does not stop the good ones, and the sender is told", half.status_code == 200 and half.json().get("partialSuccess", {}).get("rejectedLogRecords") == "1", half.text)
rows = {x["text"]: a.call(f"/api/telemetry/records/{x['id']}") for x in a.call("/api/telemetry/logs?service=cart&minutes=60")["logs"]}
check("a record with an unusable time is kept and marked, never given an invented time", set(rows) == {"fine", "time unknown"} and "arrival" in json.dumps(rows["time unknown"]) and "arrival_time" not in json.dumps(rows["fine"]), rows)

print("\n--- 5. The store of saved evidence")
feed(b, KNOWN["S08"], at["S05"])
large = report(b, at["S05"], 300, "two problems at once")  # more evidence, so that the store is full before the hourly limit of 30 runs
levels, before = [], shot(b, theirs, rr["investigationId"])["snapshot"]
for _ in range(28):
    u = b.call("/api/telemetry/snapshots")
    levels += [u["level"]] if u["level"] not in levels else []
    if u["level"] == "full":
        break
    last = look(b, large)
    if last.status_code != 200:
        break
# in a store this small, one run can jump over the narrow step of the strong warning (95%); harness/browser checks that one in a larger store
check("a warning comes before the end, and the levels only rise", levels in (["ok", "notice", "full"], ["ok", "notice", "strong-warning", "full"]), (levels, u))
saved = [(i, x["id"]) for i in (theirs, large) for x in b.call(f"/api/incidents/{i}/runs")["runs"]]
runs = u["snapshots"]
no = look(b, theirs)
check("a full store refuses a new run and says why", no.status_code == 409 and no.json().get("code") == "snapshot_storage_full" and "full" in no.json()["error"], no.text)
kept = [shot(b, *x)["snapshot"] for x in saved]
check(f"all {runs} earlier runs are still there, each with a correct checksum", len(kept) == runs and all(k["checksumOk"] for k in kept) and before in kept)
check("the first snapshot is the same to the last character", hashlib.sha256(json.dumps(before, sort_keys=True).encode()).digest() == hashlib.sha256(json.dumps(next(k for k in kept if k["sha256"] == before["sha256"]), sort_keys=True).encode()).digest())
check("another company can still investigate", look(a, first).status_code == 200)
print(f"\n{count - failed} of {count} checks passed")
sys.exit(bool(failed))
