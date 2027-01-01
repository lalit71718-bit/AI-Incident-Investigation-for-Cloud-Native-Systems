"""Reading the telemetry of one incident: whose it is, which windows, what is missing, and what is counted. Real PostgreSQL, no model."""
import ast
import json
import sys
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
import pytest
from telemetry_data import log, metric, moment, put, report, reported, run, span
from test_telemetry import body as otlp_body, connect, fresh, log as otlp_log, send, two  # noqa: F401
from test_tenancy import app, incident, join, person  # noqa: F401

from app.intelligence import content, retrieval, scope, snapshots
from app.intelligence.errors import RunError
from app.intelligence.retrieval import Control, read

HIDDEN = "zebra-secret-7"
MIN = timedelta(minutes=1)


@pytest.fixture()
def shop(two, test_db_url):  # noqa: F811
    """Company A with an incident window of 10 minutes that ended 50 minutes ago."""
    a, b = two
    a.url = b.url = test_db_url
    a.start = moment(60).replace(second=0)  # a whole minute, so that no test depends on the second in which it runs
    a.end = a.start + 10 * MIN
    a.add = lambda *r, c=a.conn, **k: put(test_db_url, a.org, c["id"], r, **k)
    b.add = lambda *r, **k: put(test_db_url, b.org, b.conn["id"], r, **k)
    a.look = lambda start=a.start, end=a.end, environment="staging", source="synthetic": read(a.org, {"startedAt": start, "endedAt": end, "environment": environment, "source": source}, Control(30))
    return a, b


def total(e, service, window="incident", source="span"):
    g = [r for r in e.requests if (r.service, r.window, r.source) == (service, window, source)]
    return sum(r.total for r in g), sum(r.server_errors for r in g), sum(r.client_errors for r in g)


def status(e, service, signal, window="incident"):
    return next(c.status for c in e.coverage if (c.service, c.signal, c.window) == (service, signal, window))


# ---------- company, environment, kind of data ----------

def test_a_run_reads_only_its_own_company_environment_and_kind(shop):
    a, b = shop
    t = a.start + MIN
    prod, live = connect(a, "production"), connect(a, "staging", "live")
    a.add(log("orders", t, "own"), span("orders", t, 1, 1))
    a.add(log(HIDDEN, t, HIDDEN), c=prod, environment="production")
    a.add(log(HIDDEN, t, HIDDEN), c=live, source="live")
    b.add(log(HIDDEN, t, HIDDEN), span(HIDDEN, t, 1, 2, 1), metric(HIDDEN, t, "up", 0), metric(HIDDEN, t, "strange", 0))  # the same trace id as A
    e = a.look()
    assert e.services == ("orders",) and e.records == 2
    assert HIDDEN not in repr(e) and [s.service for x in e.traces for s in x.spans] == ["orders"]
    assert a.look(environment="production").services == (HIDDEN,)
    r = run(a, reported(a, a.start, a.end))
    assert r.status_code == 200 and HIDDEN not in r.text


def test_another_company_sees_no_incident_run_or_snapshot(shop):
    a, b = shop
    a.add(log("orders", a.start, HIDDEN))
    iid = reported(a, a.start, a.end)
    run_id = run(a, iid).json()["investigationId"]
    assert a.get(f"/api/incidents/{iid}/runs/{run_id}").json()["snapshot"]["checksumOk"]
    own = reported(b, a.start, a.end)
    invented = b.get("/api/incidents/sub-0000000000000000/runs")
    assert invented.status_code == 404
    for url in (f"/api/incidents/{iid}/runs", f"/api/incidents/{iid}/runs/{run_id}", f"/api/incidents/{own}/runs/{run_id}"):
        r = b.get(url)
        assert (r.status_code, r.text) == (404, invented.text), url
    r = run(b, iid)
    assert (r.status_code, r.json()) == (404, run(b, "sub-0000000000000000").json())
    assert iid not in b.get("/api/investigate").text
    u = b.get("/api/telemetry/snapshots").json()
    assert u["usedBytes"] == u["snapshots"] == 0 and a.get("/api/telemetry/snapshots").json()["snapshots"] == 1
    r = run(b, own).json()
    assert r["scope"]["records"] == 0 and HIDDEN not in json.dumps(r)
    with psycopg.connect(a.url) as c:
        assert c.execute("SELECT count(*) FROM run_leases").fetchone()[0] == 0


def test_the_request_cannot_choose_the_company(shop):
    a, b = shop
    a.add(log("orders", a.start, HIDDEN))
    for k in ({"orgId": a.org}, {"org_id": a.org}, {"company": a.org}):
        assert report(b, a.start, a.end, **k).status_code == 400
    r = b.post("/api/incidents", json={"title": "t", "alerts": "a", "org_id": a.org, "orgId": a.org, "telemetryScope": {"start": a.start.isoformat(), "end": a.end.isoformat(), "environment": "staging", "source": "synthetic"}})
    x = b.post("/api/investigate", json={"incidentId": r.json()["incident"]["id"], "orgId": a.org, "org_id": a.org})
    assert x.json()["scope"]["records"] == 0 and HIDDEN not in x.text


def test_roles(shop):
    a, _ = shop
    iid = reported(a, a.start, a.end)
    rid = run(a, iid).json()["investigationId"]
    for role, may_submit, may_run in (("manager", 200, 200), ("sre", 200, 200), ("developer", 200, 200), ("auditor", 403, 403)):
        c = join(a.app, a, role, role)
        assert report(c, a.start, a.end).status_code == may_submit
        assert run(c, iid).status_code == may_run
        assert c.get(f"/api/incidents/{iid}/runs/{rid}").status_code == c.get(f"/api/incidents/{iid}/runs").status_code == c.get("/api/telemetry/snapshots").status_code == 200


def test_the_database_refuses_a_mix_of_companies(shop):
    a, b = shop
    iid, other = reported(a, a.start, a.end), reported(b, a.start, a.end)
    rid = run(a, iid).json()["investigationId"]
    with psycopg.connect(a.url, autocommit=True) as c:
        text = "{}"
        for investigation, inc, org in ((rid, iid, b.org), (rid, other, a.org), (rid, other, b.org)):
            with pytest.raises(psycopg.errors.IntegrityError):
                c.execute("INSERT INTO investigation_snapshots (investigation_id,incident_id,org_id,engine,read_at,content,bytes,sha256) VALUES (%s,%s,%s,'x',now(),%s,2,encode(sha256(%s),'hex'))", (investigation, inc, org, text, text.encode()))
        x, y = sorted((iid, other))
        for org in (a.org, b.org):
            with pytest.raises(psycopg.errors.ForeignKeyViolation):
                c.execute("INSERT INTO incident_links (id,org_id,incident_a,incident_b,kind,relation,points,investigation_a,investigation_b,reasons) VALUES (gen_random_uuid(),%s,%s,%s,'similar','similar',70,%s,%s,'{}')", (org, x, y, rid, rid))
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute("INSERT INTO run_leases VALUES (%s,%s,gen_random_uuid(),now(),now())", (iid, b.org))


# ---------- scope and windows ----------

NOW = datetime(2026, 5, 1, 12, tzinfo=timezone.utc)
GOOD = {"start": "2026-05-01T10:00:00Z", "end": "2026-05-01T10:30:00Z", "environment": "staging", "source": "live"}


def test_times_become_utc():
    s = scope.parse(GOOD | {"start": "2026-05-01T15:30:00+05:30", "end": "2026-05-01T06:30:00-04:00"}, NOW)
    assert (s["startedAt"].isoformat(), s["endedAt"].isoformat()) == ("2026-05-01T10:00:00+00:00", "2026-05-01T10:30:00+00:00")


@pytest.mark.parametrize("change", [
    {"start": None}, {"start": ""}, {"start": "2026-05-01T10:00:00"}, {"start": "2026-05-01"}, {"start": 1777629600}, {"start": "soon"}, {"start": "2026-05-01T12:00:01Z", "end": None}, {"start": "0001-01-01T00:00:00+14:00"}, {"start": "1999-01-01T00:00:00Z", "end": None},
    {"end": "2026-05-01T10:30:00"}, {"end": "2026-05-01T10:00:59Z"}, {"end": "2026-05-01T09:00:00Z"}, {"end": "2026-05-01T12:00:01Z"}, {"start": "2026-05-01T04:29:59Z"},
    {"environment": None}, {"environment": ""}, {"environment": "a,b"}, {"environment": ["staging"]}, {"environment": "Staging"}, {"environment": "x" * 41}, {"environment": "staging' OR '1'='1"},
    {"source": None}, {"source": "all"}, {"source": ["live"]}, {"source": "live,synthetic"}, {"orgId": "x"}, {"service": "orders"},
])
def test_an_unclear_scope_is_refused(change):
    with pytest.raises(RunError) as e:
        scope.parse(GOOD | change, NOW)
    assert e.value.status == 400 and e.value.code == "invalid_scope"


@pytest.mark.parametrize("raw", [[], "staging", 5, {}, {"start": GOOD["start"]}])
def test_an_incomplete_scope_is_refused(raw):
    with pytest.raises(RunError):
        scope.parse(raw, NOW)


def test_windows():
    s = lambda start, end, at=NOW: scope.build("o", {"startedAt": start, "endedAt": end, "environment": "staging", "source": "live"}, at)
    w = s(NOW - 60 * MIN, NOW - 20 * MIN)
    assert (w.lead, w.earlier) == (w.start - 10 * MIN, w.start - 50 * MIN) and not w.open and not w.preliminary  # as long as the incident
    assert s(NOW - 60 * MIN, NOW - 58 * MIN).earlier == NOW - 85 * MIN  # at least 15 minutes
    assert s(NOW - 60 * MIN, NOW - 2 * MIN).preliminary is False and s(NOW - 60 * MIN, NOW - 1.9 * MIN).preliminary
    still = s(NOW - 60 * MIN, None)
    assert still.open and still.preliminary and still.end == NOW
    s(NOW - 360 * MIN, NOW)
    for start, end in ((NOW - 361 * MIN, None), (NOW - 0.5 * MIN, None)):
        with pytest.raises(RunError):
            s(start, end)


def test_the_edges_of_the_windows_count_once(shop):
    a, _ = shop
    ms = timedelta(milliseconds=1)
    begin = a.start - 25 * MIN
    a.add(*(log("orders", t) for t in (begin - ms, begin, a.start - 10 * MIN - ms, a.start - 10 * MIN, a.start - ms, a.start, a.end - ms, a.end)))
    assert {c.window: c.count for c in a.look().coverage if c.signal == "logs"} == {"earlier": 2, "lead": 2, "incident": 2}


def test_intake_keeps_the_scope_and_shows_it(shop):
    a, _ = shop
    r = report(a, a.start, a.end).json()
    want = {"start": a.start.isoformat(), "end": a.end.isoformat(), "environment": "staging", "source": "synthetic"}
    assert r["incident"]["scope"] == want and r["warning"] is None and r["parsedItems"] == 0
    listed = {i["id"]: i for i in a.get("/api/investigate").json()["incidents"]}
    assert listed[r["incident"]["id"]]["scope"] == want
    assert all("scope" not in i for i in listed.values() if i["source"] != "submitted")
    both = a.post("/api/incidents", json={"title": "t", "alerts": "a", "telemetryText": "10:00 [log] x: y", "telemetryScope": want})
    assert both.status_code == 400
    assert report(a, a.start, a.end, environment="").status_code == 400


def test_the_table_refuses_half_a_scope(shop):
    a, _ = shop
    iid, pasted = reported(a, a.start, a.end), incident(a)
    with psycopg.connect(a.url, autocommit=True) as c:
        for sql in ("environment=NULL", "started_at=NULL", "data_class=NULL", "ended_at=started_at", "data_class='mixed'"):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(f"UPDATE incidents SET {sql} WHERE id=%s", (iid,))
        for sql in ("environment='staging'", "ended_at=now()", "started_at=now()"):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(f"UPDATE incidents SET {sql} WHERE id=%s", (pasted,))
        c.execute("UPDATE incidents SET ended_at=NULL WHERE id=%s", (iid,))


# ---------- missing, late, expired, incomplete, shortened ----------

def test_missing_is_neither_healthy_nor_a_fault(shop):
    a, _ = shop
    a.add(log("quiet", a.start - 20 * MIN), log("orders", a.start))
    e = a.look()
    assert status(e, "quiet", "logs") == "missing" and status(e, "quiet", "logs", "earlier") == "present"
    c = {(c.service, c.signal): c for c in e.coverage if c.window == "incident"}
    assert c["quiet", "logs"].usual and not c["quiet", "traces"].usual and c["quiet", "logs"].count == 0
    assert not [r for r in e.requests if r.service == "quiet"]  # no zeros are invented
    r = run(a, reported(a, a.start, a.end)).json()
    assert r["outcome"] == "insufficient" and r["hypotheses"] == [] and "quiet logs" in json.dumps(r["steps"])
    empty = run(a, reported(a, a.start - 300 * MIN, a.start - 290 * MIN)).json()
    assert empty["outcome"] == "insufficient" and "No telemetry is stored" in empty["outcomeReason"]


def test_gaps_need_more_than_three_missing_readings(shop):
    a, _ = shop
    at = lambda s: a.start - 25 * MIN + timedelta(seconds=s)
    ticks = [s for s in range(0, 2100, 15)]
    a.add(*(metric("orders", at(s), "up", 1) for s in ticks if not 1600 <= s < 1645))   # three missing
    a.add(*(metric("stock", at(s), "up", 1) for s in ticks if not 1600 <= s < 1660))    # four missing
    a.add(*(metric("late", at(s), "up", 1) for s in ticks if s < 1800))                 # stops and never comes back
    a.add(*(metric("other", at(s), "own_metric", 1) for s in ticks if s < 1800))        # unknown: not judged
    e = a.look()
    assert {g.service: g.missing for g in e.gaps} == {"stock": 4, "late": 20} and all(g.every_s == 15 for g in e.gaps)
    assert [status(e, s, "metrics") for s in ("orders", "stock", "late", "other")] == ["present", "gap", "gap", "present"]
    assert e.unknown_metrics == ("own_metric",) and not [r for r in e.readings if r.name == "own_metric"]


def test_records_that_arrive_later_are_counted_but_never_added(shop):
    a, _ = shop
    a.add(log("orders", a.start), log("orders", a.start))
    iid = reported(a, a.start, a.end)
    r = run(a, iid).json()
    url = f"/api/incidents/{iid}/runs/{r['investigationId']}"
    before = a.get(url).json()
    assert before["lateRecords"] == 0
    a.add(log("orders", a.end - MIN), log("orders", a.end), log("orders", a.start - 5 * MIN))  # the second is after the window
    after = a.get(url).json()
    assert after["lateRecords"] == 2 and after["snapshot"] == before["snapshot"] and after["snapshot"]["content"]["scope"]["records"] == 2
    assert run(a, iid).json()["scope"]["records"] == 4


def test_one_run_sees_one_state_of_the_data(shop, monkeypatch):
    """Records stored while the run reads are in none of its parts."""
    a, _ = shop
    a.add(log("orders", a.start), span("orders", a.start, 1, 1))
    real, added = retrieval._span_requests, []

    def meanwhile(q):
        added.append(a.add(log("orders", a.start, "too late"), span("orders", a.start, 2, 2)))
        return real(q)

    monkeypatch.setattr(retrieval, "_span_requests", meanwhile)
    e = a.look()
    assert added and e.records == 2 and total(e, "orders")[0] == 1 and len(e.traces) == 1 and len(e.log_lines) == 1


def test_an_incident_that_is_still_open_is_preliminary(shop):
    a, _ = shop
    a.add(log("orders", moment(3)))
    r = run(a, reported(a, moment(5))).json()
    assert r["preliminary"] and r["scope"]["openEnd"] and r["scope"]["windows"]["incident"]["end"] == r["scope"]["readAt"]
    assert not run(a, reported(a, a.start, a.end)).json()["preliminary"]


def test_expired_telemetry(shop):
    a, _ = shop
    day = timedelta(days=1)
    old = moment() - 8 * day
    iid = reported(a, old, old + 10 * MIN)
    r = run(a, iid)
    assert r.status_code == 409 and r.json()["code"] == "telemetry_expired" and "7 days" in r.json()["error"]
    assert "investigation_failed" in a.get(f"/api/audit/export?incidentId={iid}").text and a.get(f"/api/incidents/{iid}/runs").json()["runs"] == []
    # historical data that arrived today is complete, however old its times are
    a.add(*(log("orders", old + n * MIN) for n in range(-25, 10)))
    assert run(a, iid).status_code == 200
    # the earlier window is gone, the incident is still there
    edge = moment() - 7 * day + 20 * MIN
    a.add(log("orders", edge), metric("orders", edge, "up", 1))
    e = a.look(edge, edge + 10 * MIN)
    assert set(e.expired) == {"earlier"} and status(e, "orders", "logs", "earlier") == "no longer stored" and status(e, "orders", "logs") == "present"


def test_a_record_without_its_own_time_says_nothing_about_order(shop):
    a, _ = shop
    bad = ["timestamp_missing", "timestamp_is_arrival_time"]
    a.add(log("orders", a.start, issues=bad), log("orders", a.start + MIN), span("orders", a.start, 1, 1) | {"issues": bad}, metric("orders", a.start, "up", 1) | {"issues": bad})
    e = a.look()
    assert [x.own_time for x in e.log_lines] == [False, True] and not e.traces[0].spans[0].own_time and not e.readings[0].own_time
    assert next(c.arrival_time for c in e.coverage if (c.signal, c.window) == ("logs", "incident")) == 1


def test_shortened_is_said_with_numbers_and_counts_stay_complete(shop, monkeypatch):
    a, _ = shop
    monkeypatch.setattr(retrieval, "MAX_LINES", 4)
    monkeypatch.setattr(retrieval, "MAX_POINTS", 5)
    monkeypatch.setattr(retrieval, "OPENED", {"failed": 2, "slow": 1, "normal": 1})
    ids = a.add(*(log("orders", a.start + timedelta(seconds=n), f"failed order {n}") for n in range(10)))
    a.add(*(metric("orders", a.start + timedelta(seconds=n), "up", 1) for n in range(4)), *(metric("orders", a.start + timedelta(seconds=n), "db_client_connections", 1) for n in range(4)))
    a.add(*(span("orders", a.start + timedelta(seconds=n), n + 1, n + 1, ms=n + 1, code=500 if n < 5 else 200) for n in range(20)))
    e = a.look()
    cut = {s.what: (s.used, s.available) for s in e.shortened}
    assert cut == {"error log lines": (4, 10), "metric points": (4, 8)}
    assert [x.id for x in e.log_lines] == [*ids[:2], *ids[-2:]]                      # oldest and newest half
    p, = e.log_patterns
    assert (p.count, p.pattern, p.ref.count) == (10, "failed order #", 10)            # every line counted
    assert {r.measure for r in e.readings} == {"health"}                             # whole series only, the best known first
    assert total(e, "orders") == (20, 5, 0) and next(t for t in e.trace_counts).failed == 5
    assert [(t.group, t.ms) for t in e.traces] == [("failed", 1), ("failed", 2), ("normal", 6), ("slow", 20)]
    assert status(e, "orders", "logs") == "shortened" and status(e, "orders", "traces") == "present"
    assert a.look().traces == e.traces and a.look().log_lines == e.log_lines         # never random


def test_too_much_or_too_slow_stops_without_a_result(shop, monkeypatch):
    a, _ = shop
    a.add(*(log(f"s{n}", a.start) for n in range(12)))
    iid = reported(a, a.start, a.end)
    with monkeypatch.context() as m:
        m.setattr(retrieval, "MAX_ROWS", 5)
        r = run(a, iid)
        assert r.status_code == 409 and r.json()["code"] == "too_much_data"
    with monkeypatch.context() as m:
        m.setattr(retrieval, "READ_S", 0)
        r = run(a, iid)
        assert r.status_code == 504 and r.json()["code"] == "too_slow"
    with monkeypatch.context() as m:
        m.setattr(retrieval, "MAX_SERVICES", 3)
        e = a.look()
        assert len(e.services) == 3 and ("services", 3, 12) in [(s.what, s.used, s.available) for s in e.shortened]
    assert a.get(f"/api/incidents/{iid}/runs").json()["runs"] == []
    assert run(a, iid).status_code == 200


# ---------- numbers ----------

def test_requests_from_spans(shop):
    a, _ = shop
    t = a.start + timedelta(seconds=5)
    a.add(span("orders", t, 1, 1, ms=100, code=200), span("orders", t, 2, 2, ms=200, code=503), span("orders", t, 3, 3, ms=300, code=404, status="error"), span("orders", t, 4, 4, ms=400, status="error"),
          span("orders", t, 1, 5, 1, kind="client", code=500), span("orders", t, 1, 6, 1, kind="internal"))
    e = a.look()
    r, = e.requests
    assert (r.total, r.server_errors, r.client_errors, r.p50_ms, r.p95_ms, r.ref.count) == (4, 2, 1, 250, pytest.approx(385), 4)
    assert e.request_coverage.share is None and "not known" in content.coverage_text(e)


def test_requests_from_counters_and_their_coverage(shop):
    a, _ = shop
    at = lambda s: a.start + timedelta(seconds=s)
    c = lambda s, v, code: metric("orders", at(s), "http_requests_total", v, "counter", code=code)
    a.add(c(-15, 100, "200"), c(0, 110, "200"), c(15, 130, "200"), c(30, 4, "200"), c(45, 10, "200"),  # restarted between 15 and 30: +10 +20 +4 +6
          c(15, 5, "500"), c(30, 6, "500"))                                                             # a new series while the service was already read: +5 +1
    a.add(*(span("orders", at(n), n + 1, n + 1) for n in range(23)))
    e = a.look()
    assert total(e, "orders", source="counter") == (46, 6, 0)
    assert (e.request_coverage.stored, e.request_coverage.counted, e.request_coverage.share) == (23, 46, 0.5)


def test_requests_from_histograms(shop):
    a, _ = shop
    at = lambda s: a.start + timedelta(seconds=s)
    h = lambda s, n, code="200": metric("orders", at(s), "http_request_duration_seconds", 1, "histogram", "s", {"count": sum(n), "sum": 1, "bounds": [0.1, 0.5], "buckets": n}, code=code)
    a.add(h(0, [10, 0, 0]), h(15, [20, 10, 0]), h(30, [20, 20, 0]), h(0, [0, 0, 1], "500"), h(15, [0, 0, 5], "500"))
    r, = a.look().requests
    assert (r.source, r.total, r.server_errors) == ("histogram", 34, 4) and r.p50_ms == pytest.approx(240) and r.p95_ms == 500


def test_metrics_in_base_units(shop):
    a, _ = shop
    at = lambda s: a.start + timedelta(seconds=s)
    ids = a.add(*(metric("orders", at(s), "process_cpu_seconds_total", v, "counter") for s, v in ((0, 10), (10, 15), (20, 1))), metric("orders", at(0), "container_cpu_usage_seconds_total", 1, "counter"),
                metric("orders", at(0), "process_memory_utilization_ratio", 0.8), metric("orders", at(0), "db_client_connections", 7, state="used"), metric("orders", at(0), "up", 0))
    e = a.look()
    assert [(r.at, r.value, r.ids) for r in e.readings if r.measure == "cpu"] == [(at(10), 0.5, tuple(ids[:2])), (at(20), 0.1, tuple(ids[1:3]))]
    assert {(r.measure, r.value) for r in e.readings if r.measure != "cpu"} == {("memory", 0.8), ("connections", 7), ("health", 0)}


def test_own_time_and_incomplete_traces(shop):
    a, _ = shop
    at = lambda ms: a.start + timedelta(milliseconds=ms)
    a.add(span("gateway", at(0), 1, 1, ms=1000), span("gateway", at(100), 1, 2, 1, ms=500, kind="client", peer__service="orders"), span("gateway", at(300), 1, 3, 1, ms=500, kind="client", db__system="postgresql"),
          span("orders", at(150), 1, 4, 2, ms=400), span("orders", at(0), 2, 5, 99, ms=10))
    e = a.look()
    one, two_ = sorted(e.traces, key=lambda t: t.trace_id)
    assert {s.span_id[-1]: s.own_ms for s in one.spans} == {"1": 300, "2": 100, "3": 500, "4": 400}  # steps side by side count once
    assert [s.calls for s in one.spans if s.kind == "client"] == ["orders", "db:postgresql"]
    assert two_.spans[0].parent_missing and [(t.total, t.incomplete) for t in e.trace_counts] == [(2, 1)]


def test_log_patterns_and_references(shop):
    a, _ = shop
    ids = a.add(log("orders", a.start, "order 17 failed for 3f2a8c1e-0000-4000-8000-123456789abc"), log("orders", a.start + MIN, "order 18 failed for 9f2a8c1e-0000-4000-8000-123456789abc"), log("orders", a.start, "all fine 1", "INFO"))
    e = a.look()
    p, = e.log_patterns
    assert p.pattern == "order # failed for #" and p.count == 2 and p.ref.ids == tuple(ids[:2]) and (p.first, p.last) == (a.start, a.start + MIN)
    assert a.look().log_patterns == e.log_patterns


# ---------- the parts and what they may do ----------

def test_the_evidence_cannot_be_changed(shop):
    e = shop[0].look()
    with pytest.raises(FrozenInstanceError):
        e.records = 5
    with pytest.raises(FrozenInstanceError):
        e.scope.org_id = "x"


def test_only_retrieval_reads_telemetry_and_nothing_can_call_a_model():
    folder = Path(retrieval.__file__).parent
    for f in folder.glob("*.py"):
        text = f.read_text(encoding="utf8")
        names = {a.name for n in ast.walk(ast.parse(text)) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names} | {n.module or "" for n in ast.walk(ast.parse(text)) if isinstance(n, ast.ImportFrom)}
        if f.name != "retrieval.py":
            assert "telemetry_re" + "cords" not in text and not names & {"telemetry_store", "otlp"}, f.name
        assert not names & {"investigate", "adk_agent", "baseline", "httpx", "google", "genai", "model_identity", "requests", "urllib"} and "gemini" not in text.lower().replace("gemini requests", ""), f.name
    for name in ("evidence.py", "scope.py", "content.py", "facts.py", "settings.py", "anomalies.py", "dependencies.py", "scoring.py", "timeline.py", "citations.py"):
        assert " db" not in "".join(l for l in (folder / name).read_text().splitlines() if "import" in l), name


def test_a_telemetry_run_never_calls_gemini(shop, monkeypatch):
    a, _ = shop
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-key")
    from app import main

    monkeypatch.setattr(main, "investigate", lambda *x, **k: pytest.fail("the old engine was used"))
    import httpx

    monkeypatch.setattr(httpx, "post", lambda *x, **k: pytest.fail("a request left the server"))
    a.add(log("orders", a.start))
    r = run(a, reported(a, a.start, a.end)).json()
    assert r["mode"] == "telemetry" and "No model was used" in r["note"] and all(h["status"] and "gemini" not in str(h).lower() for h in r["hypotheses"])
    assert a.get("/api/stats").json()["model_runs"] == 0


def test_the_snapshot_holds_no_raw_record_and_no_secret(shop):
    a, _ = shop
    a.add(log("orders", a.start, "login failed password=hunter2secret for x", attributes={"exception.stacktrace": "File /srv/private.py"}))
    iid = reported(a, a.start, a.end)
    r = run(a, iid)
    s = a.get(f"/api/incidents/{iid}/runs/{r.json()['investigationId']}")
    for t in (r.text, s.text):
        assert "secret_raw" not in t and "hunter2secret" not in t and "private.py" not in t
    c = s.json()["snapshot"]["content"]
    assert c["settingsSha256"] == content.SETTINGS_SHA and c["companyId"] == a.org and c["logPatterns"][0]["ref"]["records"] == 1


def test_very_many_services_still_fit_into_one_snapshot(shop):
    a, _ = shop
    long = "x" * 80
    a.add(*(r for n in range(100) for w in (-20, -5, 1) for r in (log(f"{long}{n}", a.start + w * MIN, chr(65 + n % 26) * 480 + "é" * 20 + chr(97 + n // 26)), span(f"{long}{n}", a.start + w * MIN, n * 40 + w + 21, n + 1), metric(f"{long}{n}", a.start + w * MIN, "up", 1))))
    iid = reported(a, a.start, a.end)
    r = run(a, iid)
    assert r.status_code == 200, r.text
    s = a.get(f"/api/incidents/{iid}/runs/{r.json()['investigationId']}").json()["snapshot"]
    c = s["content"]
    assert s["bytes"] <= snapshots.MAX_ONE and len(c["services"]) == 100
    assert c["leftOut"]["logPatterns"] + len(c["logPatterns"]) == 300 and len(r.json()["evidence"]["coverage"]) == 900
    assert len(c["coverage"]) + c["leftOut"].get("coverage", 0) == 900


def test_two_reads_give_the_same_evidence(shop):
    a, _ = shop
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab" / "benchmark"))
    from render import render

    s = next(x for x in json.loads((Path(__file__).resolve().parents[2] / "lab" / "benchmark" / "scenarios.json").read_text(encoding="utf-8"))["scenarios"] if x["id"] == "S02")
    data = render(s, int(a.start.timestamp() * 1e9), "staging")
    for signal, batches in data.items():
        for b in batches:
            r = send(a, a.conn["key"], signal, b)
            assert r.status_code == 200 and not r.json(), r.text
    end = a.start + timedelta(seconds=s["incident_s"])
    e, f = a.look(end=end), a.look(end=end)
    assert e.services and e.requests and e.readings and e.traces and not e.shortened
    assert {k: v for k, v in vars(e).items() if k not in ("scope", "recent")} == {k: v for k, v in vars(f).items() if k not in ("scope", "recent")}
    spans, counted = total(e, "api-gateway", source="span"), total(e, "api-gateway", source="counter")
    assert spans[0] and abs(spans[0] - counted[0]) <= 0.05 * spans[0] + 10
    assert s["id"] not in repr(e)
