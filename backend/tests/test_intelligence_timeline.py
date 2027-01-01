"""When it happened, when it was over, who was affected, and what cannot be known. Times written by hand into a real PostgreSQL."""
from datetime import datetime, timedelta

import pytest
from telemetry_data import log, metric, reported, run, span
from test_intelligence_retrieval import MIN, shop  # noqa: F401
from test_intelligence_scoring import SEC, SHOP, bad, ok, world  # noqa: F401
from test_telemetry import connect, fresh, two  # noqa: F401
from test_tenancy import app, incident, join, person  # noqa: F401

from app.intelligence import citations
from app.intelligence import run as runs


def look(a, **k):
    r = run(a, reported(a, a.start, a.end, **k))
    assert r.status_code == 200, r.text
    return r.json()["analysis"]


def orders(a, *at, code=200, ms=50.0, service="orders", first=1):
    """One request at each of these seconds after the start."""
    a.add(*(span(service, a.start + s * SEC, a.n + i, a.n + i, ms=ms, code=code) for i, s in enumerate(at, first)))
    a.n += len(at) + 1


@pytest.fixture()
def one(world):  # noqa: F811
    """A service with a good earlier window that then fails ten times: at 0, 2 ... 18 seconds."""
    world.n = 1000
    orders(world, *(-1500 + 5 * i for i in range(60)))
    return world


def broken(a, **k):
    orders(a, *range(0, 20, 2), **({"code": 500} | k))


def spread(n, seconds, first=20):
    return [first + seconds * i / (n - 1) for i in range(n)]


def at(a, x):
    return (datetime.fromisoformat(x) - a.start).total_seconds()


# ---------- recovery: five minutes and ten requests ----------

@pytest.mark.parametrize("n,seconds,back", [(10, 300, True), (9, 300, False), (10, 299, False), (200, 299, False), (10, 500, True)])
def test_the_exact_condition(one, n, seconds, back):
    a = one
    broken(a)
    orders(a, *spread(n, seconds))
    r = look(a)["timeline"]["recovery"]
    x, = r["services"]
    assert (r["status"], x["status"]) == (("recovered",) * 2 if back else ("not shown",) * 2)
    assert at(a, x["lastSeen"]) == 18 and x["goodRequestsAfter"] == n and x["observedSeconds"] == seconds
    if back:
        assert at(a, r["at"]) == 20 and r["secondsAfterStart"] == 20 and r["withinSeconds"] == 0
    else:
        assert r["at"] is None and "at least 10 good requests over at least 5 minutes are needed" in x["text"]


def test_a_relapse_is_no_recovery(one):
    a = one
    broken(a)
    orders(a, *spread(40, 400))
    orders(a, 500, 502, 504, 506, code=500)
    orders(a, *spread(15, 60, 510))
    x, = look(a)["timeline"]["recovery"]["services"]
    assert x["status"] == "not shown" and at(a, x["lastSeen"]) == 506


def test_a_single_failure_afterwards_is_normal(one):
    """The same rule as for a new fault: at least 3 failures. The one failure is no reason to begin counting again."""
    a = one
    broken(a)
    orders(a, *spread(200, 500))
    orders(a, 401, code=500)
    r = look(a)["timeline"]["recovery"]
    assert r["status"] == "recovered" and at(a, r["at"]) == 20


def test_failures_that_go_on_slowly_are_no_recovery(one):
    a = one
    broken(a)
    orders(a, *range(20, 560, 10))
    orders(a, *range(100, 560, 100), code=500)
    x, = look(a)["timeline"]["recovery"]["services"]
    assert x["status"] == "not shown" and at(a, x["lastSeen"]) == 500


def test_client_errors_do_not_prevent_recovery(one):
    a = one
    broken(a)
    orders(a, *spread(30, 400))
    orders(a, *range(25, 400, 20), code=404)
    assert look(a)["timeline"]["recovery"]["status"] == "recovered"


def test_slow_requests_recover_too(one):
    a = one
    broken(a, code=200, ms=2000.0)
    orders(a, *spread(100, 400))
    r = look(a)["timeline"]["recovery"]
    assert r["status"] == "recovered" and at(a, r["at"]) == 20 and "slow request" in r["services"][0]["text"]


def test_no_request_afterwards_is_no_recovery(one):
    broken(one)
    x, = look(one)["timeline"]["recovery"]["services"]
    assert x["status"] == "not shown" and "No good one followed" in x["text"]


def test_all_services_must_be_normal_again(one):
    a = one
    for i in range(60):
        a.add(span("stock", a.start - (1500 - 5 * i) * SEC, 9000 + i, 9000 + i))
    broken(a)
    orders(a, *spread(30, 400))
    orders(a, *range(0, 590, 10), code=500, service="stock")
    r = look(a)["timeline"]["recovery"]
    assert {x["service"]: x["status"] for x in r["services"]} == {"orders": "recovered", "stock": "not shown"} and r["status"] == "not shown" and "stock" in r["text"] and "orders" not in r["text"]


def counter(a, seconds, good, failed):
    a.add(metric("orders", a.start + seconds * SEC, "http_requests_total", good, "counter", code="200"), metric("orders", a.start + seconds * SEC, "http_requests_total", failed, "counter", code="500"))


def test_recovery_from_counters_alone_is_known_to_the_minute(world):
    """No traces: 30 requests a minute, 10 of them failing in the first two minutes."""
    a = world
    good = failed = 0
    for m in range(-24, 10):
        failed += 10 if m in (0, 1) else 0
        good += 20 if m in (0, 1) else 30
        counter(a, m * 60 + 30, good, failed)
    r = look(a)["timeline"]["recovery"]
    x, = r["services"]
    assert r["status"] == "recovered" and at(a, r["at"]) == 120 and r["withinSeconds"] >= 60 and x["goodRequestsAfter"] == 240


def test_counters_that_still_count_failures_are_believed(one):
    """The stored traces look good again, but the counter goes on seeing failures that nobody stored."""
    a = one
    broken(a)
    orders(a, *spread(30, 500))
    good = failed = 0
    for m in range(-24, 10):
        good, failed = good + 30, failed + (15 if m >= 0 else 0)
        counter(a, m * 60 + 30, good, failed)
    assert look(a)["timeline"]["recovery"]["status"] == "not shown"


def test_reachable_again_without_requests_is_not_enough(world):
    a = world
    a.traffic.requests(a.before, 40, ok("shop", ok("payment"))).write()
    a.add(*(metric("payment", a.start + s * SEC, "up", 0 if 0 <= s < 60 else 1) for s in range(-1500, 600, 15)))
    t = look(a)["timeline"]
    x, = t["recovery"]["services"]
    assert x["status"] == "not shown" and "Reachable again from" in x["text"] and "no request was seen" in x["text"]
    changes = [(at(a, e["at"]), e["text"], e["withinSeconds"]) for e in t["events"] if e["kind"] == "health-change"]
    assert changes == [(0, "Not reachable any more", 15), (60, "Reachable again", 15)]


# ---------- the order of events ----------

def test_the_timeline_uses_the_times_of_the_telemetry(world):
    """Memory rises three minutes before the reported start, error lines follow at 30 s, failing requests at 60 s."""
    a = world
    a.traffic.requests(a.before, 40, ok("shop", ok("orders"))).requests(a.start + 60 * SEC, 10, bad("shop", bad("orders"))).requests(a.start + 90 * SEC, 200, ok("shop", ok("orders"))).write()
    a.add(*(metric("orders", a.start + s * SEC, "process_memory_utilization_ratio", 0.97 if -180 <= s < 90 else 0.4) for s in range(-1500, 600, 15)))
    a.add(*(log("orders", a.start + (30 + i) * SEC, "no room for the cart") for i in range(6)))
    r = look(a)
    ev = [(at(a, e["at"]), e["kind"], e["service"]) for e in r["timeline"]["events"]]
    assert ev == sorted(ev, key=lambda e: e[0])
    for want in ((-180, "first-signal", "orders"), (-180, "metric", "orders"), (0, "incident", None), (30, "logs", "orders"), (60, "errors", "shop"), (60, "failed-traces", None), (78, "failed-traces", None), (90, "metric", "orders"), (90, "recovered", "shop")):
        assert want in ev, (want, ev)
    assert [e["kind"] for e in r["timeline"]["events"] if e["beforeTheIncident"]] == ["first-signal", "metric"]
    created = r["timeline"]["events"][-1]
    assert created["kind"] == "created" and created["timeFrom"] == "AEGIS" and datetime.fromisoformat(created["at"]) > a.end
    assert all(e["timeFrom"] == "telemetry" for e in r["timeline"]["events"] if e["kind"] not in ("created", "incident"))


def test_records_without_a_time_of_their_own_are_not_placed(one):
    a = one
    orders(a, *spread(30, 400))
    a.add(*(log("orders", a.start + (30 + i) * SEC, "disk error", issues=["timestamp_is_arrival_time"]) for i in range(6)))
    t = look(a)["timeline"]
    assert not [e for e in t["events"] if e["kind"] in ("logs", "first-signal")]
    u, = t["undated"]
    assert (u["service"], u["signal"]) == ("orders", "logs") and "not known" in u["text"] and u["evidence"]


def test_a_quiet_window_has_only_the_two_times_of_the_incident(one):
    orders(one, *spread(30, 500, 5))
    t = look(one)["timeline"]
    assert [e["kind"] for e in t["events"]] == ["incident", "created"] and t["recovery"]["status"] == "nothing to recover from" and t["notKnown"] == []


# ---------- missing traces ----------

def test_a_service_stops_sending_and_its_caller_becomes_slower(world):
    """The trace of the caller has a hole where payment was, so its own time seems to grow and the scoring names it, with low confidence. This is said at once."""
    a = world
    a.traffic.requests(a.before, 100, ok("shop", ok("payment")), 5).requests(a.start, 120, ok("shop", ms=900.0), 5).write()
    r = look(a)
    cause, = r["problems"][0]["causes"]
    assert (cause["service"], cause["confidence"]) == ("shop", "low") and "payment, which shop calls, sent no traces any more. The trouble may lie there instead" in cause["open"]
    x, = r["timeline"]["notKnown"]
    assert (x["service"], x["signal"], x["stillSends"]) == ("payment", "traces", []) and x["expectedRecords"] > 10
    stop = next(e for e in r["timeline"]["events"] if e["kind"] == "telemetry-stops")
    assert stop["service"] == "payment" and stop["at"] == x["lastRecord"] and at(a, stop["at"]) < 0
    seen = {c["caller"]: "" for c in x["seenByCallers"]}
    for c in x["seenByCallers"]:
        seen[c["caller"]] += c["text"]
    assert "Requests become slow" in seen["shop"] and "Called payment 100 times in the earlier window" in seen["shop"]
    said = " | ".join(x["cannotBeEstablished"])
    for part in ("whether requests still reached payment", "whether payment failed or became slower itself", "when payment was normal again", "the extra time of shop was spent in shop itself or in waiting for payment", "whether payment stopped or only its telemetry"):
        assert part in said
    assert next(i for i in r["impact"] if i["service"] == "payment")["label"] == "not known"


def test_calls_that_name_the_silent_service_are_shown_from_the_callers_side(world):
    a = world
    a.traffic.requests(a.before, 100, ok("shop", ok("payment")), 5).requests(a.start, 120, ok("shop", ("call:payment", 700, False, [])), 5).write()
    a.add(*(log("payment", a.start + s * SEC, "still here", "INFO") for s in range(0, 600, 30)))
    r = look(a)
    assert r["answer"] == "insufficient evidence" and not any(p["causes"] for p in r["problems"])
    x, = r["timeline"]["notKnown"]
    assert "whether payment caused the trouble of shop" in " ".join(x["cannotBeEstablished"])
    assert x["stillSends"] == ["logs"] and "recorded 120 calls for which payment sent no step of its own" in x["seenByCallers"][0]["text"]
    assert not any("still reached" in c or "only its telemetry" in c for c in x["cannotBeEstablished"])


def test_a_service_with_little_traffic_is_not_called_silent(world):
    """9 records in 15 minutes: ten minutes without one is nothing special."""
    a = world
    a.traffic.requests(a.before, 5, ok("report"), 180).requests(a.before, 100, ok("shop"), 5).requests(a.start, 120, ok("shop"), 5).write()
    assert look(a)["timeline"]["notKnown"] == []


# ---------- impact over all causes ----------

def test_every_kind_of_impact(world):
    """payment fails: order directly, gateway over order; mail only once; cron has its own trouble; stock is fine; audit hardly sends anything."""
    a = world
    good = ok("gateway", ok("order", ok("payment"), ok("stock")))
    a.traffic.requests(a.before, 40, good).requests(a.before, 20, ok("mail", ok("payment"))).requests(a.before, 20, ok("cron")).requests(a.start, 20, bad("gateway", bad("order", bad("payment"), ok("stock"))))
    a.traffic.requests(a.start + 100 * SEC, 1, bad("mail", bad("payment"))).requests(a.start + 110 * SEC, 9, bad("mail")).requests(a.start + 200 * SEC, 20, bad("cron")).requests(a.start, 2, ok("audit")).write()
    r = look(a)
    label = {x["service"]: x["label"] for x in r["impact"]}
    assert label["payment"] == "suspected cause" and label["order"] == "direct" and label["gateway"] == "indirect" and label["stock"] == "no observed fault" and label["audit"] == "not known"
    of_payment = next(c for p in r["problems"] for c in p["causes"] if c["service"] == "payment")
    single = {x["service"]: x["label"] for x in of_payment["impact"]}
    assert single["mail"] == "possibly affected" and single["cron"] == "separate problem"
    way = next(x for x in r["impact"] if x["service"] == "gateway")
    assert way["path"] == ["gateway", "order", "payment"] and way["requests"] == 20 and way["cause"] == "payment"
    assert "not a proof" in next(x for x in r["impact"] if x["service"] == "stock")["text"]


def test_without_a_cause_nobody_is_called_affected(one):
    a = one
    orders(a, *spread(30, 500, 5))
    a.add(*(metric("orders", a.start + s * SEC, "process_memory_utilization_ratio", 0.97 if s >= 0 else 0.4) for s in range(-1500, 600, 15)))
    x, = look(a)["impact"]
    assert x["label"] == "not known" and "No cause was named" in x["text"]


# ---------- every statement has evidence ----------

def test_a_statement_without_evidence_is_never_saved(one, monkeypatch):
    a = one
    broken(a)
    iid = reported(a, a.start, a.end)
    real = citations.Book.close

    def forget(self):
        out = real(self)
        self.a["timeline"]["events"][0]["evidence"] = []
        return out

    monkeypatch.setattr(runs.Book, "close", forget)
    assert run(a, iid).status_code == 500 and a.get(f"/api/incidents/{iid}/runs").json()["runs"] == []
    monkeypatch.setattr(runs.Book, "close", lambda self: (real(self), self.a["observed"][0].update(evidence=["S999"]))[0])
    assert run(a, iid).status_code == 500 and a.get(f"/api/incidents/{iid}/runs").json()["runs"] == []


def test_a_window_without_any_telemetry_still_has_its_evidence(world):
    a = world
    iid = reported(a, a.start, a.end)
    r = run(a, iid).json()
    c = a.get(f"/api/incidents/{iid}/runs/{r['investigationId']}").json()["snapshot"]["content"]
    assert r["outcome"] == "insufficient" and citations.problems(c) == [] and r["analysis"]["evidence"] == ["I1"]
