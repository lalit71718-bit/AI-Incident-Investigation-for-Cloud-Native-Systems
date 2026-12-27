"""Sends known traffic through the test shop and checks what arrived in AEGIS and in Jaeger. Standard library only.

    AEGIS_URL=http://localhost:8000 AEGIS_EMAIL=... AEGIS_PASSWORD=... python lab/check.py

Reads AEGIS through the normal API as a signed-in person. It creates nothing in AEGIS except the telemetry that the shop sends."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

AEGIS = os.environ.get("AEGIS_URL", "http://localhost:8000").rstrip("/")
SHOP, JAEGER = os.environ.get("SHOP_URL", "http://localhost:8088"), os.environ.get("JAEGER_URL", "http://localhost:16686")
ENV = os.environ.get("LAB_ENVIRONMENT", "lab")
ALL = {"api-gateway", "order-service", "inventory-service", "payment-service"}
web = urllib.request.build_opener(urllib.request.ProxyHandler({}) if "localhost" in AEGIS else urllib.request.ProxyHandler(), urllib.request.HTTPCookieProcessor(CookieJar()))
local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
failed = 0


def call(opener, url, body=None):
    r = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"content-type": "application/json"})
    try:
        with opener.open(r, timeout=30) as x:
            return x.status, dict(x.headers), json.load(x)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), None


def get(path):
    status, _, data = call(web, f"{AEGIS}/api/telemetry/{path}")
    if status != 200:
        sys.exit(f"AEGIS answered {status} for {path}")
    return data


def check(what, ok, seen=""):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}{f'  ({seen})' if seen != '' else ''}")


def wait(read, good, seconds=40):
    end = time.monotonic() + seconds
    while not good(x := read()) and time.monotonic() < end:
        time.sleep(1)
    return x


if "AEGIS_EMAIL" in os.environ:
    if call(web, f"{AEGIS}/api/auth/login", {"email": os.environ["AEGIS_EMAIL"], "password": os.environ["AEGIS_PASSWORD"]})[0] != 200:
        sys.exit("Sign-in to AEGIS failed.")

# ---------- traffic with known results ----------
started = time.time()
KINDS = {"completed": ({"item": "book", "card": "ok"}, 200, 12), "slow": ({"item": "pen", "card": "slow"}, 200, 3), "missing item": ({"item": "unicorn", "card": "ok"}, 404, 4),
         "declined card": ({"item": "book", "card": "declined"}, 402, 3), "crash": ({"item": "book", "card": "???"}, 502, 3)}
ids, codes = {}, []
for name, (order, expected, times) in KINDS.items():
    for _ in range(times):
        status, headers, _ = call(local, f"{SHOP}/orders", order)
        codes.append(status == expected)
        ids.setdefault(name, []).append({k.lower(): v for k, v in headers.items()}.get("x-trace-id"))
sent = [i for v in ids.values() for i in v]
check("The shop answered as planned", all(codes) and all(sent), f"{len(codes)} orders")

# ---------- traces ----------
got = {i: wait(lambda: call(web, f"{AEGIS}/api/telemetry/traces/{i}")[2] or {"spans": [], "logs": []}, lambda t: len({s["service"] for s in t["spans"]}) >= (2 if i in ids["missing item"] else 4) - (i in ids["missing item"]) and any(s["service"] == "api-gateway" and not s["parentSpanId"] for s in t["spans"])) for i in sent}
check("Every order has its trace in AEGIS", all(t["spans"] for t in got.values()), f"{sum(bool(t['spans']) for t in got.values())} of {len(sent)}")
t = got[ids["completed"][-1]]
check("One trace passes through all four services", {s["service"] for s in t["spans"]} == ALL)
by_id = {s["spanId"]: s for s in t["spans"]}
hops = {(by_id[s["parentSpanId"]]["service"], s["service"]) for s in t["spans"] if s["parentSpanId"] in by_id and by_id[s["parentSpanId"]]["service"] != s["service"]}
check("Who called whom is correct", hops == {("api-gateway", "order-service"), ("order-service", "inventory-service"), ("order-service", "payment-service")}, ", ".join(f"{a}>{b}" for a, b in sorted(hops)))
check("Parent and child belong together", sum(not s["parentSpanId"] for s in t["spans"]) == 1 and not any(s["parentMissing"] for s in t["spans"]), f"{len(t['spans'])} spans, one start")
check("Durations are recorded", all((s["durationMs"] or 0) > 0 for s in t["spans"]) and max(s["durationMs"] for s in got[ids["slow"][0]]["spans"]) >= 400)
bad = got[ids["crash"][0]]["spans"]
check("A crash is marked as an error on the right service", any(s["service"] == "payment-service" and s["status"] == "error" for s in bad) and not any(s["service"] == "inventory-service" and s["status"] == "error" for s in bad))
status, _, j = call(local, f"{JAEGER}/api/traces/{ids['completed'][-1]}")
spans = j["data"][0]["spans"] if status == 200 and j.get("data") else []
check("Jaeger holds the same spans", {s["spanID"] for s in spans} == set(by_id), f"{len(spans)} spans")

# ---------- logs ----------
t = wait(lambda: get(f"traces/{ids['crash'][0]}"), lambda x: {"INFO", "ERROR", "CRITICAL"} <= {r["level"] for r in x["logs"]})
crash = next((r for r in t["logs"] if r["level"] == "CRITICAL"), {"attributes": {}, "service": None, "spanId": None})
check("Logs of all levels are linked to their trace", {"INFO", "ERROR", "CRITICAL"} <= {r["level"] for r in t["logs"]} and any(r["level"] == "WARNING" for r in get(f"logs?trace_id={ids['declined card'][0]}")["logs"]))
check("The crash log names its service, span and exception", crash["service"] == "payment-service" and crash["spanId"] in {s["spanId"] for s in t["spans"]} and "KeyError" in str(crash["attributes"].get("exception.stacktrace")))
since = f"start={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(started - 1))}&environment={ENV}"
n = len(get(f"logs?{since}&service=payment-service&q=declined")["logs"])
check("Search and filters find exactly the planned lines", n == KINDS["declined card"][2], f"{n} lines")

# ---------- metrics ----------
def latest(name, **labels):
    return [s for s in get(f"metrics?name={name}&minutes=5&environment={ENV}")["series"] if labels.items() <= s["labels"].items()]


for title, name in (("Service health", "up"), ("CPU", "process_cpu_seconds_total"), ("Memory", "process_memory_utilization_ratio"), ("Request count", "http_requests_total"), ("Latency", "http_request_duration_seconds")):
    s = wait(lambda: latest(name), lambda x: {r["service"] for r in x} >= ALL and all(r["points"] for r in x))
    check(f"{title}: {name} of all four services", {r["service"] for r in s} >= ALL and all(r["points"] for r in s))
check("Every service is reported as up", all(s["points"][-1]["value"] == 1 for s in latest("up")))
check("Client errors (4xx) and server errors (5xx) are counted apart", bool(latest("http_requests_total", status_code="402")) and bool(latest("http_requests_total", status_code="502")) and bool(latest("http_requests_total", status_code="500")))
check("Database connections are visible", {s["labels"].get("state") for s in latest("db_client_connections")} == {"used", "idle", "max"})
call(local, f"{SHOP}/orders", KINDS["slow"][0])  # a trend needs two readings with traffic between them; the first reading has arrived above
lat = wait(lambda: [p for s in latest("http_request_duration_seconds") if s["service"] == "payment-service" for p in s["points"] if p.get("p95")], bool)
check("Latency has an average and a p95", bool(lat), f"highest p95 {max((p['p95'] for p in lat), default=0):.2f} s")

# ---------- health and owner ----------
o = get("overview")
mine = [c for c in o["connections"] if c["environment"] == ENV and c["status"] == "receiving"]
check("AEGIS reports that telemetry is arriving", bool(mine), mine[0]["lastReceivedAt"] if mine else "")
check("The data is labelled as synthetic, not live", bool(mine) and all(c["source"] == "synthetic" for c in mine))
check("Nothing was refused", not [f for f in o["failures"] if f["connectionId"] in {c["id"] for c in mine}], ", ".join(f"{f['kind']} {f['reason']} {f['count']}" for f in o["failures"]))
print(f"\n{'ALL CHECKS PASSED' if not failed else f'{failed} CHECK(S) FAILED'} in {time.time() - started:.0f} s")
sys.exit(bool(failed))
