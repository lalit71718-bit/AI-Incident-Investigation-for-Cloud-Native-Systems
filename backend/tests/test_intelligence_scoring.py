"""Anomalies, dependencies and the scoring of root causes, against numbers that were worked out by hand. Real PostgreSQL, no model."""
import json
import time
from datetime import timedelta
from types import SimpleNamespace

import psycopg
import pytest
from telemetry_data import log, metric, reported, run, span
from test_intelligence_retrieval import MIN, shop  # noqa: F401
from test_telemetry import connect, fresh, two  # noqa: F401
from test_tenancy import app, incident, join, person  # noqa: F401

from app import db
from app.intelligence import anomalies, retrieval, scoring
from app.intelligence.settings import SCORING, slower, slower_sql

SEC = timedelta(seconds=1)


class Traffic:
    """Requests with their traces. A call is (service, ms of its own, failed, calls below, extras)."""

    def __init__(self, a):
        self.a, self.trace, self.sid, self.rows = a, 0, 0, []

    def step(self, at, tree, parent):
        service, own, bad, below, *more = tree
        self.sid += 1
        me, place, now = self.sid, len(self.rows), at + timedelta(milliseconds=own / 2)
        for b in below:
            now += timedelta(milliseconds=self.step(now, b, me))
        ms = (now - at) / timedelta(milliseconds=1) + own / 2
        extra = more[0] if more else {}
        if service.startswith("db:"):
            r = span(self.caller(parent), at, self.trace, me, parent, ms, "client", None, "error" if bad else "unset", "query", db__system__name=service[3:], **extra)
        elif service.startswith("call:"):
            r = span(self.caller(parent), at, self.trace, me, parent, ms, "client", None, "error" if bad else "unset", "POST", http__url=f"http://{service[5:]}:8080/x", **extra)
        else:
            r = span(service, at, self.trace, me, parent, ms, "server", 500 if bad else 200, **extra)
        self.rows.insert(place, r)
        self.names[me] = r["service"]
        return ms

    def caller(self, parent):
        return self.names[parent] if parent in self.names else self.next_caller

    def requests(self, start, n, tree, every=2.0):
        for i in range(n):
            self.trace += 1
            self.names, self.next_caller = Names(tree, self.sid), tree[0]
            self.step(start + i * every * SEC, tree, None)
        return self

    def write(self, **k):
        self.a.add(*self.rows, **k)
        self.rows = []


class Names(dict):
    """span number -> service, known before the parent itself is written."""

    def __init__(self, tree, first):
        super().__init__()
        self.count = first
        self.walk(tree, None)

    def walk(self, tree, caller):
        self.count += 1
        self[self.count] = caller if tree[0].startswith(("db:", "call:")) else tree[0]
        me = self[self.count]
        for b in tree[3]:
            self.walk(b, me)


def ok(service, *below, ms=10.0):
    return service, ms, False, list(below)


def bad(service, *below, ms=10.0):
    return service, ms, True, list(below)


@pytest.fixture()
def world(shop):  # noqa: F811
    a, b = shop
    a.traffic = Traffic(a)
    a.before = a.start - 25 * MIN  # inside the earlier window

    def answer(**k):
        e = a.look(**k)
        return scoring.analyse(e, anomalies.find(e))

    a.answer = answer
    return a


def of(result, service, problem=0):
    return next(c for c in result["problems"][problem]["candidates"] if c["service"] == service)


def seen(result):
    return {(o["service"], o["signal"]) for o in result["observed"]}


def labels(result, problem=0, cause=0):
    return {x["service"]: x["label"] for x in result["problems"][problem]["causes"][cause]["impact"]}


SHOP = ok("gateway", ok("order", ok("inventory"), ok("payment")))


# ---------- the formula ----------

def test_the_example_of_the_design(world):
    """payment crashes for some cards: 80 points, all others 0."""
    a = world
    broken = bad("gateway", bad("order", ok("inventory"), bad("payment")))
    a.traffic.requests(a.before, 40, SHOP).requests(a.start, 20, SHOP).requests(a.start + 60 * SEC, 10, broken).write()
    a.add(*(log("payment", a.start + (60 + i * 2) * SEC, "card service crashed", "CRITICAL") for i in range(10)), *(log("order", a.start + (60 + i * 2) * SEC, "payment answered 500") for i in range(10)))
    r = a.answer()
    parts = {s: of(r, s)["parts"] for s in ("payment", "order", "gateway", "inventory")}
    zero = dict.fromkeys("OFKTCENL", 0)
    assert parts == {"payment": zero | {"O": 35, "F": 15, "K": 10, "T": 5, "C": 15}, "order": zero | {"K": 10, "T": 5, "C": 15, "E": -30}, "gateway": zero | {"K": 5, "T": 5, "C": 15, "E": -30}, "inventory": zero | {"C": 15, "N": -15}}
    assert [(c["service"], c["points"]) for c in r["problems"][0]["candidates"]] == [("payment", 80), ("order", 0), ("gateway", 0), ("inventory", 0)]
    cause, = r["problems"][0]["causes"]
    assert (r["answer"], cause["service"], cause["failure"], cause["confidence"], cause["level"]) == ("suspected cause", "payment", "errors", "high", "hypothesis")
    assert labels(r) == {"gateway": "indirect", "inventory": "no observed fault", "order": "direct"}


def test_a_request_with_two_origins_is_divided(world):
    """6 requests fail in a, 4 in both a and b: a has (6 + 4/2) / 10 = 0.8, b 0.2. Points: 28 and 7."""
    a = world
    a.traffic.requests(a.before, 20, ok("gate", ok("a"), ok("b"))).requests(a.start, 6, bad("gate", bad("a"), ok("b"))).requests(a.start + 12 * SEC, 4, bad("gate", bad("a"), bad("b"))).write()
    r = a.answer()
    p, = r["problems"]
    assert (of(r, "a")["originFailed"], of(r, "b")["originFailed"]) == (0.8, 0.2) and (of(r, "a")["parts"]["O"], of(r, "b")["parts"]["O"]) == (28, 7)
    assert p["failedRequests"] == 10 and p["causes"][0]["service"] == "a"


def test_extra_time_counts_parallel_steps_once(world):
    """a: 100 ms, with b and c side by side for 80 ms: 20 ms of its own. Later 620 ms of its own, b 280: extra 600 and 200."""
    a, rows = world, []

    def one(n, at, own, b_ms):
        rows.extend([span("a", at, n, n * 10, None, own + max(b_ms, 80)), span("b", at + own / 2 * SEC / 1000, n, n * 10 + 1, n * 10, b_ms), span("c", at + own / 2 * SEC / 1000, n, n * 10 + 2, n * 10, 80)])

    for i in range(20):
        one(i + 1, a.before + i * SEC, 20, 80)
    for i in range(20):
        one(i + 100, a.start + i * SEC, 620, 280)
    a.add(*rows)
    r = a.answer()
    assert (of(r, "a")["originSlow"], of(r, "b")["originSlow"], of(r, "c")["originSlow"]) == (0.75, 0.25, 0)
    assert of(r, "a")["parts"]["O"] == 26.2  # 35 x 0.75, rounded for the page


def test_later_and_first(world):
    """The database is slow a minute before its caller begins to fail for other reasons."""
    a = world
    a.traffic.requests(a.before, 40, ok("shop", ("db:mysql", 10, False, []))).requests(a.start, 30, ok("shop", ("db:mysql", 900, False, []))).requests(a.start + 60 * SEC, 20, bad("shop", ("db:mysql", 900, False, []))).write()
    r = a.answer()
    db, caller = of(r, "db:mysql")["parts"], of(r, "shop")["parts"]
    assert db["F"] == 20 and db["T"] == 5  # the caller became slow at the same moment
    assert ("db:mysql", "database") in seen(r) and ("shop", "latency") in seen(r) and caller["E"] == -30


def test_every_point_can_be_calculated_again_from_the_saved_run(world):
    a = world
    a.traffic.requests(a.before, 40, SHOP).requests(a.start, 15, SHOP).requests(a.start + 30 * SEC, 12, bad("gateway", bad("order", ok("inventory"), bad("payment")))).requests(a.start + 60 * SEC, 4, bad("gateway", bad("order", bad("inventory")))).write()
    iid = reported(a, a.start, a.end)
    saved = a.get(f"/api/incidents/{iid}/runs/{run(a, iid).json()['investigationId']}").json()["snapshot"]["content"]
    rules = saved["settings"]["scoring"]
    assert rules == SCORING
    for p in saved["result"]["analysis"]["problems"]:
        roots = {c["service"] for c in p["candidates"] if c["originFailed"]}
        mine = [t for t in saved["tracePatterns"] if t["failed"] and roots & set(t["origins"])]
        for c in p["candidates"]:
            o, s = c["parts"], [x for t in mine for x in t["shares"] if x["of"] == c["service"]]
            total = sum(t["requests"] for t in mine)
            assert o["O"] == round(rules["origin"] * sum(t["requests"] / len(t["origins"]) for t in mine if c["service"] in t["origins"]) / total, 1)
            assert o["C"] == round(rules["coverage"] * sum(t["requests"] for t in mine if any(x["of"] == c["service"] for x in t["shares"])) / total, 1)
            steps = sum(x["badSteps"] for x in s)
            assert o["E"] == round(-rules["explained"] * sum(x["explained"] for x in s) / steps if steps else 0, 1)
            assert c["points"] == pytest.approx(min(100, max(0, sum(o.values()))), abs=0.4)


def test_the_opened_examples_change_nothing(world, monkeypatch):
    a = world
    a.traffic.requests(a.before, 60, SHOP).requests(a.start, 150, SHOP, 1).requests(a.start + 100 * SEC, 260, bad("gateway", bad("order", ok("inventory"), bad("payment"))), 1).write()
    many = a.look()
    monkeypatch.setattr(retrieval, "OPENED", {"failed": 5, "slow": 3, "normal": 2})
    few = a.look()
    assert len(few.traces) <= 10 < len(many.traces) <= 200
    assert few.facts == many.facts and scoring.analyse(few, anomalies.find(few)) == scoring.analyse(many, anomalies.find(many))
    assert sum(p.requests for p in many.facts.patterns) == 260


def test_the_rule_for_slow_is_the_same_in_the_database(test_db_url):
    pairs = [(now, before) for now in (0, 10, 59, 60, 61, 99, 100, 149, 150, 200, 299, 300, 301, 1000, 5000) for before in (0, 1, 10, 12, 100, 200, 250, 1000)]
    with psycopg.connect(test_db_url) as c:
        for now, before in pairs:
            assert c.execute(f"SELECT {slower_sql('%(a)s::float8', '%(b)s::float8')}", {"a": now, "b": before}).fetchone()[0] == slower(now, before), (now, before)


# ---------- one signal alone ----------

def quiet(a, service="orders", **changed):
    """All known metrics of a service, normal in both windows apart from what is given for the incident."""
    rows = []
    for start, now in ((a.before, {}), (a.start, changed)):
        for i in range(12):
            t, cpu = start + i * 10 * SEC, now.get("cpu", 0.1)
            base = 0 if start == a.before else 1
            rows += [metric(service, t, "up", 0 if now.get("down") and i > 3 else 1), metric(service, t, "process_cpu_seconds_total", base * 11 + i * 10 * cpu, "counter"), metric(service, t, "process_memory_utilization_ratio", now.get("memory", 0.3)),
                     metric(service, t, "db_client_connections", now.get("used", 1), state="used"), metric(service, t, "db_client_connections", 5, state="max"),
                     metric(service, t, "http_requests_total", base * 55 + i * 5, "counter", status_code="200"), metric(service, t, "http_requests_total", i * now.get("errors", 0), "counter", status_code="500")]
    a.add(*rows)


@pytest.mark.parametrize("change,signal,level", [({"cpu": 0.8}, "cpu", "observed anomaly"), ({"memory": 0.9}, "memory", "observed anomaly"), ({"down": True}, "health", "observed fault"), ({"used": 5}, "database", "observed anomaly"), ({"errors": 2}, "errors", "observed fault")])
def test_a_single_abnormal_signal_is_reported_without_a_cause(world, change, signal, level):
    a = world
    quiet(a, **change)
    r = a.answer()
    assert [(o["service"], o["signal"], o["level"]) for o in r["observed"]] == [("orders", signal, level)]
    assert r["answer"] == "insufficient evidence" and r["missing"] and not any(p["causes"] for p in r["problems"])
    assert all(m["text"] and m["wouldHelp"] for m in r["missing"])


def test_error_lines_alone_are_an_anomaly(world):
    a = world
    a.add(*(log("orders", a.start + i * SEC, f"cannot read file {i}") for i in range(5)))
    r = a.answer()
    assert seen(r) == {("orders", "logs")} and r["answer"] == "insufficient evidence"


def test_nothing_abnormal_and_enough_requests(world):
    a = world
    quiet(a)
    r = a.answer()
    assert (r["answer"], r["observed"], r["problems"]) == ("no fault found", [], []) and "No fault found in 55 requests" in r["reason"] and "does not prove" in r["reason"]


@pytest.mark.parametrize("change", [{"cpu": 0.3}, {"memory": 0.84}, {"used": 4}])
def test_a_small_change_is_not_abnormal(world, change):
    a = world
    quiet(a, **change)
    assert a.answer()["observed"] == []


def test_a_short_peak_is_not_abnormal(world):
    a = world
    quiet(a)
    a.add(metric("orders", a.start + 5 * SEC, "up", 0), metric("orders", a.start + 65 * SEC, "process_memory_utilization_ratio", 0.97))
    assert a.answer()["observed"] == []


def test_client_errors_are_never_a_fault(world):
    a = world
    a.add(*(span("orders", a.start + i * SEC, i + 1, i + 1, code=404, status="error") for i in range(30)))
    r = a.answer()
    assert r["observed"] == [] and r["answer"] == "no fault found"


# ---------- too little to name a cause ----------

def test_cpu_and_slow_requests_from_metrics_alone_prove_no_connection(world):
    a, rows = world, []
    quiet(a, cpu=0.8)
    for start, slow in ((a.before, 0), (a.start, 1)):
        for i in range(12):
            n = i * 5
            rows.append(metric("orders", start + i * 10 * SEC, "http_request_duration_seconds", n * 1.0, "histogram", detail={"bounds": [0.1, 1, 5], "buckets": [0, 0, n, 0] if slow else [n, 0, 0, 0], "count": n, "sum": n * 1.0}))
    a.add(*rows)
    r = a.answer()
    assert {("orders", "cpu"), ("orders", "latency")} <= seen(r), r["observed"]
    assert r["answer"] == "insufficient evidence" and {m["condition"] for m in r["missing"]} == {"two kinds of data"}


def test_a_stopped_service_that_nobody_called(world):
    a = world
    quiet(a, "report-job", down=True)
    a.traffic.requests(a.before, 20, SHOP).requests(a.start, 20, SHOP).write()
    r = a.answer()
    assert seen(r) == {("report-job", "health")} and r["answer"] == "insufficient evidence" and r["problems"] == []


def test_a_stopped_service_that_was_called(world):
    a = world
    quiet(a, "payment", down=True)
    a.traffic.requests(a.before, 20, ok("order", ("call:payment", 5, False, [ok("payment")])))
    a.traffic.requests(a.start + 40 * SEC, 15, bad("order", ("call:payment", 5, True, [], {"exception__type": "ConnectError"}))).write()
    r = a.answer()
    cause, = r["problems"][0]["causes"]
    assert (cause["service"], cause["failure"], cause["open"]) == ("payment", "not reachable", "Why it stopped is not known.") and labels(r)["order"] == "direct"


def test_a_target_whose_own_traces_are_lost(world):
    """The calls to payment fail, but its own steps were never stored. The failure counts for payment, and it was reachable."""
    a = world
    a.traffic.requests(a.before, 20, ok("order", ("call:payment", 5, False, [ok("payment")]))).requests(a.start, 20, bad("order", ("call:payment", 5, True, [], {"http__status_code": "500"}))).write()
    a.add(*(log("payment", a.start + i * SEC, "request could not be completed", "CRITICAL") for i in range(20)))
    cause, = a.answer()["problems"][0]["causes"]
    assert (cause["service"], cause["failure"]) == ("payment", "errors")


def test_an_unknown_address_is_no_service(world):
    """The caller could not reach something that never sent data here. No service is invented for it."""
    a = world
    a.traffic.requests(a.before, 20, ok("order")).requests(a.start, 20, bad("order", ("call:maps.example.com", 5, True, []))).write()
    r = a.answer()
    assert {s["service"] for s in r["services"]} == {"order"} and r["dependencies"] == [] and r["problems"][0]["causes"][0]["service"] == "order"


def test_failures_as_often_as_before_are_no_new_fault_and_no_health(world):
    a = world
    for start in (a.before, a.start):
        a.traffic.requests(start, 20, ok("orders")).requests(start + 60 * SEC, 5, bad("orders"))
    a.traffic.write()
    r = a.answer()
    assert r["answer"] == "insufficient evidence" and r["observed"] == [] and "not more often than before" in r["reason"] and r["unchangedFailures"]


def test_too_few_requests(world):
    a = world
    a.traffic.requests(a.before, 20, SHOP).requests(a.start, 6, SHOP).requests(a.start + 20 * SEC, 3, bad("gateway", bad("order", bad("payment")))).write()
    r = a.answer()
    assert r["answer"] == "insufficient evidence" and r["problems"] == [] and "Too few requests" in r["reason"] and {s["status"] for s in r["services"]} == {"not known"}


def test_no_telemetry_at_all(world):
    a = world
    r = run(a, reported(a, a.start, a.end)).json()
    assert r["outcome"] == "insufficient" and "No telemetry is stored" in r["outcomeReason"] and r["hypotheses"] == []


# ---------- incomplete and missing data ----------

def test_a_missing_parent_proves_no_connection(world):
    """The spans of order are lost: gateway and payment fail in the same traces, but nothing shows how they are connected."""
    a = world
    broken = bad("gateway", bad("order", bad("payment")))
    a.traffic.requests(a.before, 30, ok("gateway", ok("order", ok("payment")))).requests(a.start, 20, broken)
    a.traffic.rows = [r for r in a.traffic.rows if not (r["service"] == "order" and r["ts"] >= a.start)]
    a.traffic.write()
    r = a.answer()
    assert not any({d["caller"], d["target"]} == {"gateway", "payment"} for d in r["dependencies"])
    assert all(x["label"] not in ("direct", "indirect") for p in r["problems"] for c in p["causes"] for x in c["impact"])
    assert all(c["confidence"] == "low" for p in r["problems"] for c in p["causes"])  # every trace is incomplete


@pytest.mark.parametrize("lost,word", [(2, "high"), (10, "medium"), (22, "low")])
def test_incomplete_traces_lower_the_confidence(world, lost, word):
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 40 - lost, bad("order", bad("payment"))).write()
    a.add(*(span("payment", a.start + i * SEC, 9000 + i, 90_000 + i, 80_000 + i, 10, code=500) for i in range(lost)), *(log("payment", a.start + i * SEC, "crash of the card reader", "CRITICAL") for i in range(5)))
    cause = a.answer()["problems"][0]["causes"][0]
    assert (cause["service"], cause["confidence"]) == ("payment", word), cause["confidenceReasons"]


def test_missing_signals_give_and_take_no_points(world):
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 20, bad("order", bad("payment"))).write()
    c = of(a.answer(), "payment")
    assert c["points"] == sum(c["parts"].values()) == 60 and {(u["part"], u["upTo"]) for u in c["couldNotBeJudged"]} == {("K", 5), ("K", 15), ("F", 15), ("F", 25)}


def test_traces_alone_give_low_confidence(world):
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 20, bad("order", bad("payment"))).write()
    cause, = a.answer()["problems"][0]["causes"]
    assert cause["confidence"] == "low" and "Only traces support it (at most low)" in cause["confidenceReasons"]


def test_without_an_earlier_window_nothing_is_called_slow(world):
    a = world
    a.traffic.requests(a.start, 20, ok("order", ok("payment"), ms=9000)).write()
    r = a.answer()
    assert r["observed"] == [] and r["problems"] == []


def test_without_an_earlier_window_confidence_is_at_most_medium(world):
    a = world
    a.traffic.requests(a.start, 20, bad("order", bad("payment"))).write()
    a.add(*(log("payment", a.start + i * SEC, "crash of the card reader", "CRITICAL") for i in range(5)))
    cause, = a.answer()["problems"][0]["causes"]
    assert cause["confidence"] == "medium" and any("no usable earlier window" in w for w in cause["confidenceReasons"])


def test_records_without_a_time_of_their_own_are_never_first(world):
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 20, bad("order", bad("payment")))
    a.traffic.rows = [r | ({"issues": ["timestamp_is_arrival_time"]} if r["service"] == "payment" else {}) for r in a.traffic.rows]
    a.traffic.write()
    c = of(a.answer(), "payment")
    assert c["parts"]["T"] == 0 and any(u["part"] == "T" for u in c["couldNotBeJudged"])


# ---------- dependencies, impact, separate problems ----------

def test_the_same_time_never_connects_two_services(world):
    a = world
    a.traffic.requests(a.before, 20, ok("red")).requests(a.before, 20, ok("blue")).requests(a.start, 20, bad("red")).requests(a.start, 20, bad("blue")).write()
    a.add(log("red", a.start, "blue is broken"))  # a name in a text does not connect them either
    r = a.answer()
    assert r["dependencies"] == [] and len(r["problems"]) == 2
    assert {p["causes"][0]["service"]: labels(r, i) for i, p in enumerate(r["problems"])} == {"red": {"blue": "separate problem"}, "blue": {"red": "separate problem"}}


def test_two_problems_on_the_same_way_stay_apart(world):
    """payment fails in half of the requests, inventory is slow in all of them. Neither lies inside the other."""
    a = world
    a.traffic.requests(a.before, 30, SHOP)
    for i in range(20):
        a.traffic.requests(a.start + i * 4 * SEC, 1, bad("gateway", bad("order", ok("inventory", ms=900), bad("payment")))).requests(a.start + (i * 4 + 2) * SEC, 1, ok("gateway", ok("order", ok("inventory", ms=900), ok("payment"))))
    a.traffic.write()
    r = a.answer()
    assert {(c["service"], c["failure"]) for p in r["problems"] for c in p["causes"]} == {("payment", "errors"), ("inventory", "slow")} and len(r["problems"]) == 2



@pytest.mark.parametrize("own", [0, 1, 2, 3, 8])
@pytest.mark.parametrize("slow_first", [True, False])
def test_the_common_entry_service_never_joins_two_problems(world, own, slow_first):
    """red is slow and blue fails, on different routes behind one gateway. Whether the gateway also had some slow requests of its own must not matter.
    Eight of them are a real slowdown of the gateway, which may then be named as well."""
    a, n = world, 12 if own == 0 else 40
    red, blue = (40, n) if slow_first else (n, 40)
    a.traffic.requests(a.before, 30, ok("gateway", ok("red"))).requests(a.before + 5 * MIN, 30, ok("gateway", ok("blue"))).requests(a.before + 10 * MIN, 30, ok("gateway"))
    a.traffic.requests(a.start, red, ok("gateway", ok("red", ms=900)), 1.0).requests(a.start + 50 * SEC, blue, bad("gateway", bad("blue")), 1.0).requests(a.start + 100 * SEC, own, ok("gateway", ms=700)).write()
    r = a.answer()
    named = [{(c["service"], c["failure"]) for c in p["causes"]} - ({("gateway", "slow")} if own == 8 else set()) for p in r["problems"]]
    assert sorted(named, key=str) == [{("blue", "errors")}, {("red", "slow")}]
    for i, p in enumerate(r["problems"]):
        assert (own == 8 or labels(r, i)["gateway"] == "direct") and labels(r, i)["blue" if p["causes"][0]["service"] == "red" else "red"] == "separate problem"


def test_two_problems_that_fail_together_stay_one_below_a_common_service(world):
    """The other side: a and b fail in the same requests, so they are one problem, with and without failures of the gateway itself."""
    a = world
    a.traffic.requests(a.before, 30, ok("gateway", ok("a"), ok("b"))).requests(a.start, 20, bad("gateway", bad("a"), bad("b"))).requests(a.start + 60 * SEC, 5, bad("gateway", ok("a"), ok("b"))).write()
    assert len(a.answer()["problems"]) == 1

def test_fewer_than_three_shared_requests_are_only_possibly_affected(world):
    a = world
    a.traffic.requests(a.before, 20, ok("web", ok("pay"))).requests(a.before, 20, ok("web")).requests(a.start, 20, bad("pay")).requests(a.start, 2, bad("web", bad("pay"))).requests(a.start + 60 * SEC, 20, bad("web")).write()
    r = a.answer()
    n = next(i for i, p in enumerate(r["problems"]) if p["causes"][0]["service"] == "pay")
    x = next(x for x in r["problems"][n]["causes"][0]["impact"] if x["service"] == "web")
    assert (x["label"], x["requests"]) == ("possibly affected", 2)


# The rules for grouping that the design left open. docs/TELEMETRY_INVESTIGATIONS.md has the same examples.

@pytest.mark.parametrize("both,problems", [(0, 2), (2, 2), (3, 2), (4, 1)])
def test_two_origins_that_fail_in_the_same_requests(world, both, problems):
    """a fails alone 30 times, b too, and both in some requests. They belong together from 3 shared requests that are a tenth of the smaller one: 4 of 34."""
    a = world
    a.traffic.requests(a.before, 30, ok("gate", ok("a"), ok("b"))).requests(a.start, 30, bad("gate", bad("a"), ok("b"))).requests(a.start + 70 * SEC, 30, bad("gate", ok("a"), bad("b"))).requests(a.start + 140 * SEC, both, bad("gate", bad("a"), bad("b"))).write()
    assert len(a.answer()["problems"]) == problems


@pytest.mark.parametrize("alone,problems", [(19, 1), (20, 1), (21, 2)])
def test_a_fault_below_explains_at_least_half_of_the_one_above(world, alone, problems):
    """order fails in 10 requests because of payment and in some more by itself. Only its own failures count for order as an origin: 10 of at most 20 is one problem, 10 of 21 no longer."""
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 10, bad("order", bad("payment"))).requests(a.start + 30 * SEC, alone, bad("order", ok("payment"))).write()
    r = a.answer()
    assert len(r["problems"]) == problems


@pytest.mark.parametrize("own,may", [(4, False), (5, True)])
def test_a_cause_needs_a_tenth_of_the_failed_requests(world, own, may):
    """order fails in 50 requests, nearly always because of payment. Only what starts in order itself can connect it as a cause."""
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 50 - own, bad("order", bad("payment"))).requests(a.start + 200 * SEC, own, bad("order", ok("payment"))).write()
    a.add(*(log("order", a.start + i * SEC, "out of memory", "CRITICAL") for i in range(10)))
    e = a.look()
    sig = anomalies.find(e)
    p, = scoring.analyse(e, sig)["problems"]
    order = next(c for c in p["candidates"] if c["service"] == "order")
    assert order["originFailed"] == own / 50 and p["causes"][0]["service"] == "payment"
    s = scoring._Scorer(e, sig, scoring.Graph(e))
    c = scoring.Candidate("order", points=order["parts"], origin_failed=order["originFailed"])
    wants = [m["condition"] for m in s.missing(c, SimpleNamespace(traced=True))]
    assert ("a connection to the failed or slow requests" in wants) is not may


def test_a_tie_shows_both_with_low_confidence(world):
    a = world
    a.traffic.requests(a.before, 20, ok("gate", ok("a"), ok("b"))).requests(a.start, 20, bad("gate", bad("a"), bad("b"))).write()
    a.add(*(log(s, a.start + i * SEC, "crash of a reader", "CRITICAL") for s in "ab" for i in range(5)))
    r = a.answer()
    assert [c["service"] for c in r["problems"][0]["causes"]] == ["a", "b"] and {c["confidence"] for c in r["problems"][0]["causes"]} == {"low"}


def test_a_database_that_sends_nothing_is_seen_by_its_caller_only(world):
    a = world
    a.traffic.requests(a.before, 20, ok("stock", ("db:mysql", 5, False, []))).requests(a.start, 20, bad("stock", ("db:mysql", 5, True, []))).write()
    r = a.answer()
    assert [(d["caller"], d["target"], d["kind"], d["calls"], d["failed"]) for d in r["dependencies"]] == [("stock", "db:mysql", "seen by caller only", 20, 20)]
    assert r["problems"][0]["causes"][0]["service"] == "db:mysql" and labels(r)["stock"] == "direct"


def test_loops_and_repeated_steps_do_no_harm(world):
    a = world
    a.traffic.requests(a.before, 20, ok("order")).write()
    a.add(*(x for i in range(20) for x in (span("order", a.start + i * SEC, 500 + i, 1, 2, code=500), span("pay", a.start + i * SEC, 500 + i, 2, 1, code=500), span("order", a.start + i * SEC, 500 + i, 1, 2, code=500), span("self", a.start + i * SEC, 500 + i, 3, 3, code=500))))
    r = a.answer()
    assert r["answer"] in ("suspected cause", "insufficient evidence") and all(d["calls"] <= 20 for d in r["dependencies"])


# ---------- what goes out ----------

def test_every_candidate_has_evidence_for_and_against_and_no_probability(world):
    a = world
    a.traffic.requests(a.before, 40, SHOP).requests(a.start, 20, bad("gateway", bad("order", ok("inventory"), bad("payment")))).write()
    r = run(a, reported(a, a.start, a.end)).json()
    for c in r["analysis"]["problems"][0]["candidates"]:
        assert c["points"] == pytest.approx(min(100, max(0, sum(x["points"] for x in c["supports"]) + sum(x["points"] for x in c["opposes"]))), abs=0.3)
        assert c["note"] == "This shows how well the evidence fits. It is not the chance of being right."
    assert of(r["analysis"], "order")["opposes"] and of(r["analysis"], "inventory")["opposes"]
    h, = r["hypotheses"]
    assert h["confidence"] in ("low", "medium", "high") and "Against it:" in h["rationale"] and h["evidence"] and all(e["item"] in r["telemetry"] for e in h["evidence"])
    assert "probability" not in json.dumps(r).lower() and "% sure" not in json.dumps(r)


def test_other_companies_never_change_a_score(world, shop):  # noqa: F811
    a, b = world, shop[1]
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 20, bad("order", bad("payment"))).write()
    alone = a.answer()
    b.add(*(span("payment", a.start + i * SEC, i + 31, 900 + i, 61 + 2 * i, code=500) for i in range(20)), *(metric("payment", a.start + i * 10 * SEC, "up", 0) for i in range(9)))
    a.add(*(metric("payment", a.start + i * 10 * SEC, "up", 0) for i in range(9)), c=connect(a, "production"), environment="production")
    assert a.answer() == alone


def test_a_run_asks_the_database_in_few_round_trips(world, monkeypatch):
    a, calls = world, []
    real = retrieval._Reader.together
    monkeypatch.setattr(retrieval._Reader, "together", lambda self, *q: calls.append(len(q)) or real(self, *q))
    a.traffic.requests(a.start, 5, SHOP).write()
    a.look()
    assert len(calls) == 3 and sum(calls) == 12


def test_very_many_services_in_trouble_still_give_a_saved_answer(world):
    a, rows = world, []
    for k in range(90):  # 90 services with a long name, each with a problem of its own, and one that all of them call
        name = f"service-with-a-rather-long-name-{k:03d}"
        for i in range(12):
            n = 1 + k * 100 + i
            rows += [span(name, a.before + i * SEC, n, n * 10), span(name, a.start + i * SEC, 50_000 + n, 500_000 + n * 10, code=500), span("common", a.start + i * SEC, 50_000 + n, 500_001 + n * 10, 500_000 + n * 10)]
    a.add(*rows)
    r = run(a, reported(a, a.start, a.end))
    assert r.status_code == 200, r.text
    x = r.json()["analysis"]
    assert len(x["problems"]) == 10 and x["moreProblems"] == 80 and len(x["observed"]) == 90 and r.json()["snapshot"]["bytes"] <= 256 * 1024


def test_long_traces_right_after_a_large_import(world):
    """24,000 steps in 40 traces, and PostgreSQL has no statistics about them. """
    a = world
    a.add(span("job", a.start, 1, 1))
    with psycopg.connect(a.url) as c:
        c.execute("ALTER TABLE telemetry_records SET (autovacuum_enabled = off)")
        c.execute("""INSERT INTO telemetry_records (org_id,connection_id,environment,data_class,resource,raw,fingerprint,kind,service,ts,trace_id,span_id,parent_span_id,name,duration_ms,status,attributes)
                     SELECT %s,%s,'staging','synthetic','{}','{}',gen_random_uuid(),'span','svc-'||n%%7,%s::timestamptz+n*interval '20 ms',lpad((n/600+2)::text,32,'0'),lpad((n+2)::text,16,'0'),CASE WHEN n%%600>0 THEN lpad((n+1)::text,16,'0') END,'step',5,
                            CASE WHEN n%%600>590 THEN 'error' ELSE 'unset' END,'{"span.kind":"server"}' FROM generate_series(0,23999) n""", (a.org, a.conn["id"], a.start))
    began = time.monotonic()
    a.look()
    with psycopg.connect(a.url) as c:
        c.execute("ALTER TABLE telemetry_records RESET (autovacuum_enabled)")
    assert time.monotonic() - began < 4


def test_the_plans_that_were_too_slow_stay_switched_off(world, monkeypatch):
    """Whether PostgreSQL would choose one of them depends on its statistics, so this checks the switches themselves, and that they do not leak."""
    a, found = world, []
    names = "SELECT current_setting('enable_nestloop') || current_setting('enable_mergejoin') || current_setting('jit') || current_setting('transaction_read_only') AS x"
    real = retrieval._Reader.together
    monkeypatch.setattr(retrieval._Reader, "together", lambda self, *q: found.append(self.conn.execute(names).fetchone()["x"]) or real(self, *q))
    a.look()
    assert set(found) == {"offoffoffon"}
    with db.read() as conn:
        assert conn.execute(names).fetchone()["x"].startswith("onon")


# ---------- confirming and acknowledging ----------

def decide(c, iid, action, **k):
    return c.post("/api/decisions", json={"incidentId": iid, "action": action} | k)


def test_a_cause_that_was_not_named_cannot_be_confirmed(world):
    a = world
    iid = reported(a, a.start, a.end)
    assert decide(a, iid, "confirm", title="invented").status_code == 409  # never investigated
    quiet(a, memory=0.9)
    assert run(a, iid).json()["hypotheses"] == []
    r = decide(a, iid, "confirm", title="invented", hypothesisIndex=0)
    assert r.status_code == 409 and "nothing to confirm" in r.json()["error"] and r.json()["state"] == "no-diagnosis"
    assert decide(a, iid, "approve").status_code == 409
    assert "confirm" not in [e["action"] for e in a.get(f"/api/decisions?incidentId={iid}").json()["entries"]]


def test_acknowledging_a_fault_confirms_nothing_and_unlocks_nothing(world, shop):  # noqa: F811
    a, b = world, shop[1]
    quiet(a, memory=0.9)
    iid = reported(a, a.start, a.end)
    assert decide(a, iid, "acknowledge", observedIndex=0).status_code == 409  # nothing observed yet
    run(a, iid)
    for wrong in (None, 1, -1, "0", True):
        assert decide(a, iid, "acknowledge", observedIndex=wrong).status_code == 409, wrong
    r = decide(a, iid, "acknowledge", observedIndex=0)
    assert r.status_code == 200 and r.json()["state"] == "no-diagnosis" and "No root cause was confirmed" in r.json()["entry"]["detail"] and "orders memory" in r.json()["entry"]["detail"]
    assert decide(a, iid, "approve").status_code == 409 and decide(a, iid, "confirm").status_code == 409
    assert decide(b, iid, "acknowledge", observedIndex=0).status_code == 404
    with psycopg.connect(a.url) as c:
        assert c.execute("SELECT count(*) FROM decisions WHERE incident_id=%s", (iid,)).fetchone()[0] == 0
    own = decide(a, iid, "correct", correction={"service": "orders", "cause": "memory leak"})  # an engineer's own cause stays possible
    assert own.json()["state"] == "corrected"


def test_only_a_named_cause_is_confirmed_and_with_its_own_words(world):
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 20, bad("order", bad("payment"))).write()
    iid = reported(a, a.start, a.end)
    named = run(a, iid).json()["hypotheses"][0]["title"]
    assert decide(a, iid, "confirm", hypothesisIndex=1).status_code == 409 and decide(a, iid, "confirm", hypothesisIndex=-1).status_code == 409
    r = decide(a, iid, "confirm", hypothesisIndex=0, title="something else")
    assert r.json()["state"] == "confirmed" and r.json()["entry"]["detail"] == f"Diagnosis confirmed: {named}"
