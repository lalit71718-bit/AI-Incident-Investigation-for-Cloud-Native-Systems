"""Injects every fault for a short time and checks that AEGIS received exactly the signals that such a fault leaves behind, and that the shop
is normal afterwards. Standard library only. Needs the shop started with compose.faults.yaml.

    AEGIS_EMAIL=... AEGIS_PASSWORD=... python lab/check_faults.py [fault ...]

It checks the telemetry, not a diagnosis: nothing here asks AEGIS for a cause."""
import json
import os
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

import fault

AEGIS, SHOP = os.environ.get("AEGIS_URL", "http://localhost:8000").rstrip("/"), os.environ.get("SHOP_URL", "http://localhost:8088")
ENV = os.environ.get("LAB_ENVIRONMENT", "lab")
web = urllib.request.build_opener(urllib.request.ProxyHandler({}) if "localhost" in AEGIS else urllib.request.ProxyHandler(), urllib.request.HTTPCookieProcessor(CookieJar()))
local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
failed = 0
TELLS = re.compile(r"(?i)\bfaults?\b|\binject|LAB_|\bsimulat")


def call(opener, url, body=None):
    r = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"content-type": "application/json"})
    try:
        with opener.open(r, timeout=30) as x:
            return x.status, x.headers, json.load(x)
    except urllib.error.HTTPError as e:
        return e.code, e.headers, None


def get(path):
    status, _, data = call(web, f"{AEGIS}/api/telemetry/{path}")
    return data if status == 200 else sys.exit(f"AEGIS answered {status} for {path}")


def check(what, ok, seen=""):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {what}{f'  ({seen})' if seen != '' else ''}", flush=True)


class Traffic:
    """Two orders and one stock question every second. Keeps status, time and trace of every request."""
    def __init__(self):
        self.seen, self.stop, self.workers = [], threading.Event(), []

    def one(self, path, body):
        t = time.time()
        status, headers, _ = call(local, SHOP + path, body)
        self.seen.append((t, path, status, (time.time() - t) * 1000, headers.get("x-trace-id")))

    def run(self):
        n = 0
        while not self.stop.wait(1 / 3):
            w = threading.Thread(target=self.one, args=("/stock", {"item": "pen"}) if n % 3 == 2 else ("/orders", {"item": "book", "card": "ok"}))
            w.start()
            self.workers.append(w)
            n += 1

    def __enter__(self):
        self.main = threading.Thread(target=self.run)
        self.main.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        for w in [self.main, *self.workers]:
            w.join()


def spans_of(rows):
    """All spans of these requests, as AEGIS stored them. If the gateway itself fails, its answer has no trace number: then AEGIS is asked for it."""
    ids = [(r[1], r[4]) for r in rows if r[4]]
    if len(ids) < len(rows):
        first, last = min(r[0] for r in rows), max(r[0] for r in rows)
        found = get(f"traces?environment={ENV}&start={iso(first - 1)}Z&end={iso(last + 8)}Z&limit=100")["traces"]
        ids = [(t["name"].split()[-1], t["traceId"]) for t in found if t["service"] == "api-gateway"]
    out = []
    for path, i in ids:
        status, _, t = call(web, f"{AEGIS}/api/telemetry/traces/{i}")
        out.append({"path": path, "spans": t["spans"] if status == 200 else []})
    return out


def own(trace, service):
    """Own time of a service in one trace: its spans without the time of the spans below them (here they never overlap)."""
    below = {}
    for s in trace["spans"]:
        below[s["parentSpanId"]] = below.get(s["parentSpanId"], 0) + (s["durationMs"] or 0)
    return sum(max(0, (s["durationMs"] or 0) - below.get(s["spanId"], 0)) for s in trace["spans"] if s["service"] == service)


def series(name, service, start, end, **labels):
    pts = []
    for s in get(f"metrics?name={name}&minutes=10&environment={ENV}&service={service}")["series"]:
        if s["service"] == service and labels.items() <= s["labels"].items():
            pts += [p for p in s["points"] if start <= p["at"] <= end]
    return pts


def median(x):
    x = list(x)
    return statistics.median(x) if x else 0.0


def errs(trace, service):
    return [s for s in trace["spans"] if s["service"] == service and s["status"] == "error"]


PLAN = {  # name: (arguments for the fault, seconds)
    "cascade": (("slow", "payment-service", 1.0, 5500), 14),
    "slow": (("slow", "order-service", 1.0, 600), 14), "errors": (("errors", "payment-service", 0.5, 500), 14), "cpu": (("cpu", "payment-service"), 32),
    "memory": (("memory", "order-service"), 32), "down": (("down", "payment-service"), 24), "db-down": (("db-down", "inventory-service"), 16),
    "db-busy": (("db-busy", "inventory-service", 1.0, 600), 24), "two": (("two", "payment-service", 1.0, 600), 14)}


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t))


def run(name):
    args, seconds = PLAN[name]
    print(f"\n--- {name}: {fault.FAULTS[args[0]][0]}")
    with Traffic() as before:
        time.sleep(12 if name in ("cpu", "memory") else 5)
    with fault.inject(*args, seconds=seconds + 10):
        began = time.time()
        with Traffic() as during:
            time.sleep(seconds)
        ended = time.time()
    truth = json.loads(fault.TRUTH.read_text(encoding="utf-8").splitlines()[-1])
    for _ in range(40):  # back to normal: a stopped container needs a moment to start
        status, _, _ = call(local, SHOP + "/orders", {"item": "book", "card": "ok"})
        if status == 200:
            break
        time.sleep(0.5)
    with Traffic() as after:
        time.sleep(4)
    time.sleep(5)  # the last batches arrive
    a, b, c = (spans_of(x.seen) for x in (before, during, after))
    orders, asks = [t for t in b if t["path"] == "/orders"], [t for t in b if t["path"] == "/stock"]
    codes = [r[2] for r in during.seen if r[1] == "/orders"]
    bad = sum(x >= 500 for x in codes)
    s0, s1 = iso(began + 2), iso(ended + 1)
    normal = {s: median(own(t, s) for t in a if t["path"] == "/orders") for s in fault.SERVICES}
    now_ = {s: median(own(t, s) for t in orders) for s in fault.SERVICES}
    told = {m for t in (*a, *b, *c) for m in TELLS.findall(json.dumps(t))}
    check("no span says that the fault was injected", not told, ", ".join(told))
    check("normal before", all(r[2] == 200 for r in before.seen), f"{len(before.seen)} requests, own time in ms: " + ", ".join(f"{s} {v:.0f}" for s, v in normal.items()))
    others = lambda me: all(now_[s] < normal[s] + 60 for s in fault.SERVICES if s != me)
    if name == "slow":
        check("order-service itself takes at least 600 ms longer", now_["order-service"] >= normal["order-service"] + 590, f"{now_['order-service']:.0f} ms")
        check("no other service spends more time itself, and nothing fails", others("order-service") and bad == 0)
        check("stock questions, which do not use order-service, stay fast", median(r[3] for r in during.seen if r[1] == "/stock") < 150)
    if name == "cascade":
        waited = [t for t in orders if errs(t, "order-service") and errs(t, "api-gateway")]
        check("the callers give up and fail", bad == len(codes) == len(waited), f"{bad} of {len(codes)}")
        check("payment-service itself is very slow and reports no error", not any(errs(t, "payment-service") for t in orders) and now_["payment-service"] >= 5490, f"{now_['payment-service']:.0f} ms")
    if name == "errors":
        hit = [t for t in orders if errs(t, "payment-service")]
        check("half of the orders fail in payment-service", abs(len(hit) - len(orders) / 2) <= 1 and bad == len(hit), f"{len(hit)} of {len(orders)}")
        check("the callers show the failure, inventory-service does not", all(errs(t, "order-service") and errs(t, "api-gateway") and not errs(t, "inventory-service") for t in hit))
        logs = get(f"logs?minutes=5&environment={ENV}&service=payment-service&q=inconsistent")["logs"]
        check("a critical log line belongs to a failed trace", bool(logs) and logs[0]["level"] == "CRITICAL" and bool(logs[0].get("traceId")), f"{len(logs)} lines")
    if name == "cpu":
        quiet, busy = series("process_cpu_seconds_total", "payment-service", iso(began - 14), iso(began)), series("process_cpu_seconds_total", "payment-service", iso(began + 10), s1)
        rate = lambda pts: max((p["value"] for p in pts), default=0)
        check("CPU of payment-service rises by at least 0.25 cores", rate(busy) >= rate(quiet) + 0.25, f"{rate(quiet):.2f} to {rate(busy):.2f} cores")
        check("its own requests become clearly slower", now_["payment-service"] > max(5 * normal["payment-service"], normal["payment-service"] + 50), f"median own time {normal['payment-service']:.0f} to {now_['payment-service']:.0f} ms")
        check("no other service spends more time itself", others("payment-service"))
    if name == "memory":
        top, low = max((p["value"] for p in series("process_memory_utilization_ratio", "order-service", s0, s1)), default=0), min((p["value"] for p in series("process_memory_utilization_ratio", "order-service", iso(began - 14), iso(began))), default=1)
        check("memory of order-service rises above 85% of its limit", top >= 0.85 and top >= low + 0.1, f"{low:.0%} to {top:.0%}")
        check("requests stay normal: an anomaly without an effect", bad == 0 and others(None))
    if name == "down":
        up = series("up", "payment-service", iso(began + 8), s1)
        check("the health signal of payment-service is 0", bool(up) and all(p["value"] == 0 for p in up), f"{len(up)} readings")
        dead = [t for t in orders if any("payment-service" in str(s["attributes"].get("http.url")) and s["service"] == "order-service" for s in errs(t, "order-service"))]
        check("every order fails, and only the caller recorded the call", bad == len(codes) == len(dead) and not any(s["service"] == "payment-service" for t in orders for s in t["spans"]), f"{bad} of {len(codes)}")
    if name == "db-down":
        db = [t for t in orders if any(s["attributes"].get("db.system.name") == "postgresql" for s in errs(t, "inventory-service"))]
        check("the failed step is the database call of inventory-service", len(db) == len(orders) == bad, f"{len(db)} of {len(orders)}")
        check("payment-service is not reached and shows no fault", not any(s["service"] == "payment-service" for t in orders for s in t["spans"]))
        check("the health signal of inventory-service stays 1", all(p["value"] == 1 for p in series("up", "inventory-service", s0, s1)))
    if name == "db-busy":
        wait = [max((s["durationMs"] for s in t["spans"] if s["attributes"].get("db.system.name")), default=0) for t in orders]
        check("database calls wait for a connection", median(wait) >= 150, f"median {median(wait):.0f} ms, highest {max(wait, default=0):.0f} ms")
        used = [p["value"] for p in series("db_client_connections", "inventory-service", s0, s1, state="used")]
        check("all 5 connections are in use", max(used, default=0) == 5, f"readings {used}")
    if name == "two":
        check("every order fails in payment-service, without a slow inventory-service", all(errs(t, "payment-service") for t in orders) and now_["inventory-service"] < normal["inventory-service"] + 60, f"{len(orders)} orders")
        check("every stock question is slow in inventory-service, without a failure", all(own(t, "inventory-service") >= 590 and not errs(t, "inventory-service") for t in asks), f"{len(asks)} questions")
        check("the two problems share no trace and no failed service", not any(errs(t, s) for t in asks for s in fault.SERVICES))
    check("normal afterwards", all(r[2] == 200 for r in after.seen) and all(median(own(t, s) for t in c if t["path"] == "/orders") < normal[s] + 60 for s in fault.SERVICES), f"{len(after.seen)} requests")
    t0, t1 = truth["start"], truth["end"]
    check("the real start and end are recorded outside AEGIS", truth["fault"] == args[0] and t0[:19] <= iso(began + 1) and t1[:19] >= iso(ended - 1), f"{t0[11:19]} to {t1[11:19]} UTC")


if __name__ == "__main__":
    names = sys.argv[1:] or list(PLAN)
    if set(names) - set(PLAN):
        sys.exit(f"Known faults: {', '.join(PLAN)}")
    if call(web, f"{AEGIS}/api/auth/login", {"email": os.environ["AEGIS_EMAIL"], "password": os.environ["AEGIS_PASSWORD"]})[0] != 200:
        sys.exit("Sign-in to AEGIS failed.")
    for n in names:
        run(n)
    told = [r for q in ("fault", "inject", "LAB_") for r in get(f"logs?minutes=60&environment={ENV}&q={q}")["logs"]]
    print()
    check("No log line tells AEGIS that a fault was injected", not told, f"{len(told)} lines")
    print(f"\n{'ALL CHECKS PASSED' if not failed else f'{failed} CHECK(S) FAILED'}")
    sys.exit(bool(failed))
