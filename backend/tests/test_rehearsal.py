"""Failure rehearsal over the real intake tables: right and wrong predictions, tested additions, and that nothing stored ever changes."""
import time
from datetime import timedelta

import psycopg
import pytest
from telemetry_data import metric, moment, put, span
from test_tenancy import app, join, person  # noqa: F401

from app import guard, rehearsal
from app.rehearsal_model import Pretend, Target, address, book, children, fixes_for, targets, verdict

WEB, CALLS, BELOW = "zebra-front", "quokka-orders", "mango-rates"  # invented on purpose: no name may be special
ADDRESS = {CALLS: "http://10.0.0.2:8080/orders", BELOW: "http://10.0.0.3:8080/rates"}


def traffic(at, minutes=31, every=5, hidden=(), names=False, connect=False, health=False):
    """web -> calls -> (database, below). Every call is recorded by its caller and answered by the called service."""
    rows, n = [], 0
    for t in range(0, minutes * 60, every):
        n += 1
        ts, s = at - timedelta(seconds=t), lambda k: n * 100 + k  # noqa: B023
        after = lambda ms: ts + timedelta(milliseconds=ms)  # noqa: B023
        call = lambda to: {"http__url": ADDRESS[to]} | ({"peer__service": to} if names else {})
        rows += [span(WEB, ts, n, s(1), None, 40, code=200), span(WEB, after(2), n, s(2), s(1), 36, "client", 200, **call(CALLS)),
                 span(CALLS, after(4), n, s(3), s(2), 32, code=200), span(CALLS, after(6), n, s(4), s(3), 5, "client", name="INSERT", db__system="postgresql"), span(CALLS, after(14), n, s(5), s(3), 20, "client", 200, **call(BELOW)),
                 span(BELOW, after(16), n, s(6), s(5), 15, code=200)]
        if connect:
            rows.append(span(CALLS, after(5), n, s(7), s(3), 1, "client", name="connect", db__system="postgresql"))
    if health:
        rows += [metric(x, at - timedelta(seconds=t), "up", 1) for x in (WEB, CALLS, BELOW) for t in range(0, minutes * 60, 15)]
    return [r for r in rows if r["service"] not in hidden]


@pytest.fixture()
def shop(app, test_db_url):  # noqa: F811
    rehearsal.forget()
    guard.limiter.reset()
    s = type("Shop", (), {})()
    s.url, s.boss = test_db_url, person(app, "ana", "Blue Bakery")
    c = s.boss.post("/api/telemetry/connections", json={"name": "shop", "environment": "staging", "source": "synthetic"}).json()
    s.connection = c["connection"]["id"] if "connection" in c else c["id"]

    def fill(**k):
        put(s.url, s.boss.org, s.connection, traffic(moment(), **k))
        with psycopg.connect(s.url) as conn:
            conn.execute("UPDATE telemetry_connections SET last_received_at=now()")

    s.fill = fill
    yield s
    settle(s.boss)
    rehearsal.forget()


def settle(who):
    for _ in range(600):
        r = who.get("/api/monitoring/rehearsal").json()["last"]
        if not r or r["state"] != "running":
            return r
        time.sleep(0.1)
    raise AssertionError("the rehearsal did not end")


def rehearse(who, **body):
    r = who.post("/api/monitoring/rehearsal", json=body or {"environment": "staging", "source": "synthetic"})
    assert r.status_code == 200, r.text
    return settle(who)


def grid(r):
    assert r["state"] == "done", r["problem"]
    return {(c["target"], c["kind"]): (c["verdict"], (c["said"] or {}).get("service"), [f["id"] for f in c["fix"] or []]) for c in r["cells"]}


def stored(url):
    with psycopg.connect(url) as conn:
        return {t: conn.execute(f"SELECT count(*), md5(string_agg(t::text, '' ORDER BY t::text)) FROM {t} t").fetchone() for t in ("telemetry_records", "telemetry_series", "telemetry_sources", "telemetry_usage", "incidents", "investigations")}


def test_missing_data_makes_the_answer_wrong_and_the_tested_addition_makes_it_right(shop):
    shop.fill()
    before = stored(shop.url)
    g = grid(rehearse(shop.boss))
    for t in (WEB, CALLS, BELOW):
        assert g[t, "errors"] == ("found", t, []) and g[t, "slow"] == ("found", t, [])
    assert g[BELOW, "down"] == ("wrong", CALLS, ["names"]) and g[CALLS, "down"] == ("wrong", WEB, ["names"])
    assert g["db:postgresql", "slow"][0] == "found" and g["db:postgresql", "down"] == ("wrong", CALLS, ["connect"]) and ("db:postgresql", "errors") not in g
    assert g[WEB, "down"] == ("unclear", None, [])  # nobody inside calls it: without a failed request there is no cause
    assert stored(shop.url) == before


def test_when_the_company_really_adds_the_data_the_boxes_turn_green(shop):
    shop.fill(names=True, connect=True, health=True)
    r = rehearse(shop.boss)
    assert {k: v for k, v in grid(r).items() if v[0] != "found"} == {(WEB, "down"): ("unclear", None, [])}


def test_a_front_service_that_stops_is_at_least_seen_with_health_readings(shop):
    shop.fill()
    cell = next(c for c in rehearse(shop.boss)["cells"] if (c["target"], c["kind"]) == (WEB, "down"))
    assert cell["sign"]["id"] == "health" and "Not reachable" in cell["sign"]["shows"]


def test_a_service_that_sends_nothing_is_rehearsed_by_its_address(shop):
    shop.fill(hidden=(BELOW,))
    r = rehearse(shop.boss)
    assert {"name": "10.0.0.3:8080", "hidden": True, "database": False} in r["targets"]
    g = grid(r)
    assert g["10.0.0.3:8080", "errors"] == ("wrong", CALLS, ["traces"]) and g["10.0.0.3:8080", "slow"] == ("wrong", CALLS, ["traces"])
    assert g["10.0.0.3:8080", "down"] == ("wrong", CALLS, ["traces", "names"])


def test_trouble_too_little_and_nothing_are_told_in_plain_words(shop):
    assert "No traces are stored" in rehearse(shop.boss)["problem"]
    shop.fill(minutes=31, every=60)
    assert "at least 10" in rehearse(shop.boss)["problem"]


def test_a_time_with_trouble_cannot_be_rehearsed(shop):
    rows = traffic(moment())
    for r in rows:
        if r["service"] == BELOW and r["ts"] > moment(4):
            r["status"], r["attributes"]["http.status_code"] = "error", "500"
    put(shop.url, shop.boss.org, shop.connection, rows)
    r = rehearse(shop.boss)
    assert r["state"] == "failed" and "does not look normal" in r["problem"] and r["cells"] == []


def test_only_the_own_company_and_only_roles_that_may_investigate(app, shop):  # noqa: F811
    shop.fill()
    rehearse(shop.boss)
    other = person(app, "bob", "Red Bank")
    assert other.get("/api/monitoring/rehearsal").json()["last"] is None and other.get("/api/monitoring/rehearsal").json()["environments"] == []
    assert other.post("/api/monitoring/rehearsal", json={"environment": "staging", "source": "synthetic"}).status_code == 400
    viewer = join(app, shop.boss, "eve", "auditor")
    seen = viewer.get("/api/monitoring/rehearsal").json()
    assert seen["last"]["state"] == "done" and seen["canRun"] is False
    assert viewer.post("/api/monitoring/rehearsal", json={"demo": "gaps"}).status_code == 403


def test_wrong_requests_are_refused(shop):
    for b in ({}, {"environment": "staging"}, {"environment": 1, "source": "synthetic"}, {"environment": "staging", "source": "historical"}, {"demo": "../index"}, {"demo": ["gaps"]}, {"environment": "staging", "source": "synthetic", "real": True}, {"demo": "gaps", "real": "yes"}):
        assert shop.boss.post("/api/monitoring/rehearsal", json=b).status_code == 400, b
    assert shop.boss.post("/api/monitoring/rehearsal", json={"demo": "gaps", "real": True}).status_code == 409  # no predictions to compare with


@pytest.mark.parametrize("demo", [d["id"] for d in rehearsal.demos()])
def test_the_dummy_shop_predictions_are_what_really_happened(shop, demo):
    before = stored(shop.url)
    first = rehearse(shop.boss, demo=demo)
    r = rehearse(shop.boss, demo=demo, real=True)
    assert [c | {"real": None} for c in r["cells"]] == first["cells"]  # the comparison does not change a prediction
    real = [c for c in r["cells"] if c["real"]]
    assert r["compared"] and len(real) == next(d["failures"] for d in rehearsal.demos() if d["id"] == demo)
    assert [(c["target"], c["kind"]) for c in real if not c["real"]["same"]] == []
    assert stored(shop.url) == before


def test_a_failure_on_the_server_is_told_and_does_not_block_the_next_one(shop, monkeypatch):
    shop.fill()
    with monkeypatch.context() as m:
        m.setattr(rehearsal, "_company", lambda *a: 1 / 0)
        r = rehearse(shop.boss)
        assert r["state"] == "failed" and "problem on the server" in r["problem"]
    assert rehearse(shop.boss)["state"] == "done"


# ---------- the calculation alone ----------

def rows_of(spans):
    return [{"severity": None, "body": "", "value": None, "series": None, "detail": None, "connection_id": "c", "id": n + 1, "kind_": s["attributes"]["span.kind"]} | s for n, s in enumerate(spans)]


def test_names_are_learned_from_answered_calls_only():
    rows = rows_of(traffic(moment(), minutes=1))
    assert book(rows) == {"10.0.0.2:8080": CALLS, "10.0.0.3:8080": BELOW}
    assert [t.name for t in targets(rows)] == [CALLS, WEB, BELOW, "db:postgresql"] or {t.name for t in targets(rows)} == {WEB, CALLS, BELOW, "db:postgresql"}
    assert address({"attributes": {"http.url": "http://user:pw@shop.example:81/x?y"}}) == "shop.example:81"
    assert address({"attributes": {"server.address": "a", "server.port": 5}}) == "a:5"


def test_a_slow_service_makes_its_callers_wait_and_the_given_rows_stay_as_they_are():
    rows = rows_of(traffic(moment(), minutes=1))
    old = {r["id"]: (r["ts"], r["duration_ms"], dict(r["attributes"]), r["status"]) for r in rows}
    p = Pretend(rows, Target(BELOW), "slow", book(rows))
    ms = {(r["service"], r["kind_"], r["name"]): r["duration_ms"] for r in p.rows if r["trace_id"] == rows[0]["trace_id"]}
    assert ms[BELOW, "server", "GET /orders"] == pytest.approx(2015) and ms[WEB, "server", "GET /orders"] == pytest.approx(2040) and ms[CALLS, "client", "INSERT"] == 5
    assert not p.gone and {r["id"]: (r["ts"], r["duration_ms"], dict(r["attributes"]), r["status"]) for r in rows} == old


def test_a_stopped_service_sends_nothing_and_its_callers_fail():
    rows = rows_of(traffic(moment(), minutes=1))
    p = Pretend(rows, Target(CALLS), "down", book(rows))
    left = [r for r in p.rows if r["id"] not in p.gone]
    assert {r["service"] for r in left} == {WEB} and {r["status"] for r in left} == {"error"}
    assert all("http.status_code" not in r["attributes"] for r in left if r["kind_"] == "client")
    assert not children(left)[rows[0]["trace_id"], "nothing"]


def test_counters_fit_to_the_changed_requests():
    at = moment()
    rows = rows_of(traffic(at, minutes=1, every=6))
    count = lambda n: {"count": n, "sum": n * 20.0, "bounds": [50, 100], "buckets": [n, 0, 0]}
    for n, k in ((900, 30), (901, 0)):  # cumulative: 100 requests before, 200 at the end, while only ten traces are stored
        rows.append({"id": n, "connection_id": "c", "kind": "metric", "service": BELOW, "ts": at - timedelta(seconds=k - 1), "name": "http.server.duration", "series": "h", "type": "histogram", "unit": "ms", "value": 1.0, "detail": count(200 - k), "attributes": {"http.status_code": 200},
                     "trace_id": None, "span_id": None, "parent_span_id": None, "status": None, "duration_ms": None, "body": "", "severity": None, "kind_": ""})
    p = Pretend(rows, Target(BELOW), "errors", book(rows), before={("c", "h"): 100})
    assert {900, 901} <= p.gone and {s["type"] for s in p.series} == {"histogram_delta"}
    got = [r for r in p.new if r["kind"] == "metric"]
    assert {r["attributes"]["http.status_code"] for r in got} == {"500"} and sum(r["detail"]["count"] for r in got) == 100


def test_the_verdict():
    said = lambda *s: {"problems": [{"causes": [{"service": x, "failure": "errors"} for x in s]}] if s else []}
    t = Target("a")
    assert [verdict(t, said(*x))[0] for x in (("a",), (), ("b",), ("b", "a"), ("a", "b"))] == ["found", "unclear", "wrong", "unclear", "unclear"]
    assert fixes_for(Target("db:x"), "slow") == [] and fixes_for(t, "errors") == []
