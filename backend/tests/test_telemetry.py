"""Telemetry intake and explorer over HTTP: owners, isolation, repeats, failures. Real PostgreSQL, login required."""
import gzip
import json
import time

import psycopg
import pytest
from test_tenancy import app, incident, join, person  # noqa: F401

from app import config, db, guard, telemetry_routes, telemetry_store

T, S = "a" * 32, "b" * 16
JSON = "application/json"


@pytest.fixture(autouse=True)
def fresh():
    telemetry_store._waiting.clear()
    telemetry_routes.keys.forget()
    telemetry_routes.strangers.reset()
    telemetry_store._last_purge = time.monotonic()
    guard.limiter.reset()


def connect(c, environment="staging", source="synthetic"):
    r = c.post("/api/telemetry/connections", json={"name": "Shop", "environment": environment, "source": source})
    assert r.status_code == 201, r.text
    return r.json()


def ago(s=5):
    return str(time.time_ns() - int(s * 1e9))


def attrs(**k):
    return [{"key": a.replace("__", "."), "value": {"stringValue": v}} for a, v in k.items()]


def body(signal, *recs, service="orders", **resource):
    o, m, i = {"logs": ("resourceLogs", "scopeLogs", "logRecords"), "metrics": ("resourceMetrics", "scopeMetrics", "metrics"), "traces": ("resourceSpans", "scopeSpans", "spans")}[signal]
    return {o: [{"resource": {"attributes": attrs(service__name=service, **resource)}, m: [{i: list(recs)}]}]}


def log(text="hello", s=5, **k):
    return {"timeUnixNano": ago(s), "severityNumber": 9, "body": {"stringValue": text}} | k


def span(sid=S, tid=T, s=5, ms=100, **k):
    start = int(ago(s))
    return {"traceId": tid, "spanId": sid, "name": "GET /orders", "startTimeUnixNano": str(start), "endTimeUnixNano": str(start + int(ms * 1e6))} | k


def gauge(value, name="cpu", s=5, **labels):
    return {"name": name, "gauge": {"dataPoints": [{"timeUnixNano": ago(s), "asDouble": value, "attributes": attrs(**labels)}]}}


def send(c, key, signal, payload, **headers):
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    c.cookies, kept = {}, c.cookies  # a machine has no session
    try:
        return c.post(f"/api/otlp/v1/{signal}", content=data, headers={"authorization": f"Bearer {key}", "content-type": JSON} | headers)
    finally:
        c.cookies = kept


@pytest.fixture()
def two(app):  # noqa: F811
    a, b = person(app, "ana", "Company A"), person(app, "ben", "Company B")
    a.conn, b.conn = connect(a), connect(b)
    return a, b


# ---------- owner and separation ----------

def test_all_three_kinds_arrive_and_join_up(two):
    a, _ = two
    key = a.conn["key"]
    assert send(a, key, "logs", body("logs", log("paid", traceId=T, spanId=S))).json() == {}
    assert send(a, key, "traces", body("traces", span(), span("c" * 16, parentSpanId=S, kind=3))).status_code == 200
    assert send(a, key, "metrics", body("metrics", gauge(0.4))).status_code == 200
    r, = a.get("/api/telemetry/logs").json()["logs"]
    assert (r["text"], r["service"], r["environment"], r["source"], r["traceId"]) == ("paid", "orders", "staging", "synthetic", T)
    t = a.get(f"/api/telemetry/traces/{T}").json()
    assert [s["depth"] for s in t["spans"]] == [0, 1] and t["logs"][0]["text"] == "paid"
    assert a.get("/api/telemetry/metrics").json()["metrics"][0]["name"] == "cpu"
    assert a.get("/api/telemetry/metrics?name=cpu").json()["series"][0]["points"][0]["value"] == 0.4
    o = a.get("/api/telemetry/overview").json()
    assert o["connections"][0]["status"] == "receiving" and set(o["services"][0]["kinds"]) == {"log", "metric", "span"}


def test_b_sees_nothing_of_a(two):
    a, b = two
    for sig, rec in (("logs", log("zebra", traceId=T)), ("traces", span(name="zebra")), ("metrics", gauge(1, "zebra"))):
        assert send(a, a.conn["key"], sig, body(sig, rec, service="zebra")).status_code == 200
    rid = a.get("/api/telemetry/logs").json()["logs"][0]["id"]
    for url in ("logs", "logs?q=zebra", "logs?service=zebra", f"logs?trace_id={T}", "traces", "metrics", "metrics?name=zebra", "overview"):
        r = b.get(f"/api/telemetry/{url}")
        assert r.status_code == 200 and "zebra" not in r.text.replace('"name":"zebra","series":[]', ""), url
    for url in (f"records/{rid}", f"traces/{T}"):
        assert a.get(f"/api/telemetry/{url}").status_code == 200 and b.get(f"/api/telemetry/{url}").status_code == 404
    for kw in ({"headers": {"x-aegis-org": a.org}}, {"params": {"org": a.org}}):
        assert b.get("/api/telemetry/logs", **kw).status_code == 403
    assert b.delete(f"/api/telemetry/connections/{a.conn['id']}").status_code == 404


def test_the_same_trace_id_in_two_companies_stays_apart(two):
    for c, name in zip(two, ("first", "second")):
        send(c, c.conn["key"], "traces", body("traces", span(name=name)))
    for c, name in zip(two, ("first", "second")):
        assert [s["name"] for s in c.get(f"/api/telemetry/traces/{T}").json()["spans"]] == [name]


def test_a_key_cannot_write_into_another_company_or_environment(two, test_db_url):
    a, b = two
    r = send(b, b.conn["key"], "logs", body("logs", log(), aegis__org_id=a.org)).json()["partialSuccess"]
    assert r["rejectedLogRecords"] == "1" and "organization_mismatch" in r["errorMessage"]
    assert send(b, b.conn["key"], "logs", body("logs", log()), **{"x-aegis-org": a.org}).status_code == 403
    assert "environment_mismatch" in send(b, b.conn["key"], "logs", body("logs", log(), deployment__environment__name="production")).text
    assert a.get("/api/telemetry/logs").json()["logs"] == b.get("/api/telemetry/logs").json()["logs"] == []
    with psycopg.connect(test_db_url) as conn:  # and the database refuses it by itself
        row = "INSERT INTO telemetry_records (org_id,connection_id,environment,data_class,kind,service,ts,resource,raw,fingerprint) VALUES (%s,%s,%s,%s,'log','x',now(),'{}','{}',gen_random_uuid())"
        for bad in ((a.org, b.conn["id"], "staging", "synthetic"), (b.org, b.conn["id"], "production", "synthetic"), (b.org, b.conn["id"], "staging", "live")):
            with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
                conn.execute(row, bad)


def test_received_evidence_cannot_be_changed(two, test_db_url):
    a, _ = two
    send(a, a.conn["key"], "logs", body("logs", log()))
    with psycopg.connect(test_db_url) as conn, pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE telemetry_records SET body='x' WHERE org_id=%s", (a.org,))


# ---------- keys ----------

def test_intake_needs_a_valid_key(two):
    a, _ = two
    for h in ("", "Bearer", "Bearer x", "Basic abc", f"Bearer aegis_it_{'x' * 43}", f"Bearer {a.conn['key']}x"):
        assert send(a, "", "logs", body("logs", log()), authorization=h).status_code == 401, h
    assert a.post("/api/otlp/v1/logs", json=body("logs", log())).status_code == 401  # a signed-in person is not a machine
    assert send(a, a.conn["key"], "profiles", {}).status_code == 404


def test_keys_are_shown_once_and_stored_as_a_hash(two, test_db_url):
    a, _ = two
    key = a.conn["key"]
    assert key not in a.get("/api/telemetry/overview").text
    with psycopg.connect(test_db_url) as conn:
        everything = str(conn.execute("SELECT * FROM telemetry_connections").fetchall()) + str(conn.execute("SELECT * FROM audit_log").fetchall())
    assert key not in everything and key[-4:] in everything
    send(a, key, "logs", body("logs", log(f"my key is {key}")))
    assert key not in a.get("/api/telemetry/logs").text


def test_only_owners_and_admins_manage_keys_and_it_is_audited(app, two, test_db_url):  # noqa: F811
    a, _ = two
    for name, role, code in (("adam", "admin", 201), ("maya", "manager", 403), ("sam", "sre", 403), ("dev", "developer", 403), ("aud", "auditor", 403)):
        c = join(app, a, name, role)
        assert c.post("/api/telemetry/connections", json={"name": "Mine", "environment": "dev", "source": "live"}).status_code == code, role
        assert c.delete(f"/api/telemetry/connections/{a.conn['id']}").status_code == (200 if code == 201 else 403) or role != "admin"
        assert c.get("/api/telemetry/overview").status_code == 200
    with psycopg.connect(test_db_url) as conn:
        log_ = conn.execute("SELECT action,actor FROM audit_log WHERE org_id=%s AND action LIKE 'telemetry%%' ORDER BY created_at", (a.org,)).fetchall()
    assert log_ == [("telemetry_connection_created", "ana@example.com"), ("telemetry_connection_created", "adam@example.com"), ("telemetry_connection_revoked", "adam@example.com")]


def test_a_revoked_key_stops_at_once_and_its_data_stays(two):
    a, _ = two
    send(a, a.conn["key"], "logs", body("logs", log()))
    assert a.delete(f"/api/telemetry/connections/{a.conn['id']}").status_code == 200
    assert send(a, a.conn["key"], "logs", body("logs", log("late"))).status_code == 401
    assert len(a.get("/api/telemetry/logs").json()["logs"]) == 1
    o = a.get("/api/telemetry/overview").json()
    assert o["connections"][0]["status"] == "revoked" and o["failures"][0]["reason"] == "key_revoked"
    assert a.delete(f"/api/telemetry/connections/{a.conn['id']}").status_code == 404


def test_connection_input_is_checked(two):
    a, _ = two
    ok = {"name": "Shop", "environment": "staging", "source": "live"}
    for bad in ({"name": ""}, {"environment": ""}, {"environment": "a b"}, {"environment": "x" * 41}, {"source": "real"}, {"source": None}, {"source": ["live"]}):
        assert a.post("/api/telemetry/connections", json=ok | bad).status_code == 400, bad


# ---------- invalid telemetry ----------

def test_repeats_are_stored_once(two):
    a, _ = two
    p = body("logs", log("one"), log("two"))
    for _ in range(3):
        assert send(a, a.conn["key"], "logs", p).json() == {}
    assert len(a.get("/api/telemetry/logs").json()["logs"]) == 2
    assert a.get("/api/telemetry/overview").json()["services"][0]["kinds"]["log"] | {"lastReceivedAt": 0, "lastEventAt": 0} == {"stored": 2, "duplicates": 4, "lastReceivedAt": 0, "lastEventAt": 0}


def test_late_records_are_sorted_by_when_they_happened(two):
    a, _ = two
    for s in (10, 300, 60):
        send(a, a.conn["key"], "logs", body("logs", log(f"{s}s ago", s)))
        send(a, a.conn["key"], "metrics", body("metrics", gauge(s, s=s)))
    assert [r["text"] for r in a.get("/api/telemetry/logs").json()["logs"]] == ["10s ago", "60s ago", "300s ago"]
    assert [p["value"] for p in a.get("/api/telemetry/metrics?name=cpu").json()["series"][0]["points"]] == [300, 60, 10]


def test_bad_records_are_refused_counted_and_shown(two):
    a, _ = two
    r = send(a, a.conn["key"], "logs", body("logs", log("good"), 7, log(body=None, attributes=attrs(password="hunter2222")), log("no level", severityNumber=None)))
    assert r.status_code == 200 and r.json()["partialSuccess"]["rejectedLogRecords"] == "2"
    assert {x["text"] for x in a.get("/api/telemetry/logs").json()["logs"]} == {"good", "no level"}
    o = a.get("/api/telemetry/overview")
    assert {(f["reason"], f["count"]) for f in o.json()["failures"]} == {("malformed_record", 1), ("log_without_text", 1)} and "hunter2222" not in o.text


@pytest.mark.parametrize("payload,headers,code,reason", [
    (b"{", {}, 400, "request_malformed"), (b"\xff\xff", {"content-type": "application/x-protobuf"}, 400, "request_malformed"), (b"{}", {"content-type": "text/plain"}, 415, "content_type_not_supported"),
    (b"{}", {"content-encoding": "br"}, 415, "content_encoding_not_supported"), (b"nope", {"content-encoding": "gzip"}, 400, "request_malformed"), (gzip.compress(b"{}" * 99)[:-9], {"content-encoding": "gzip"}, 400, "request_malformed"),
    (b"x" * (telemetry_routes.MAX_PACKED + 1), {}, 413, "request_too_large"), (gzip.compress(b" " * (telemetry_routes.MAX_UNPACKED + 1)), {"content-encoding": "gzip"}, 413, "request_too_large"),
    (json.dumps(body("logs", *[1] * (telemetry_routes.MAX_RECORDS + 1))).encode(), {}, 413, "too_many_records"),
])
def test_unusable_requests_are_visible_to_the_company(two, payload, headers, code, reason):
    a, b = two
    assert send(a, a.conn["key"], "logs", payload, **headers).status_code == code
    assert [f["reason"] for f in a.get("/api/telemetry/overview").json()["failures"]] == [reason]
    assert b.get("/api/telemetry/overview").json()["failures"] == []


def test_gzip_and_protobuf(two):
    from google.protobuf.json_format import ParseDict
    from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest, ExportLogsServiceResponse
    a, _ = two
    wire = ParseDict(body("logs", log("packed"), log("")), ExportLogsServiceRequest()).SerializeToString()
    r = send(a, a.conn["key"], "logs", gzip.compress(wire), **{"content-type": "application/x-protobuf", "content-encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/x-protobuf"
    assert ExportLogsServiceResponse.FromString(r.content).partial_success.rejected_log_records == 1
    assert a.get("/api/telemetry/logs").json()["logs"][0]["text"] == "packed"


def test_a_database_outage_asks_for_a_retry_and_is_reported_later(two, monkeypatch):
    a, _ = two
    real = db.connect

    def down(*_):
        raise psycopg.OperationalError("gone")

    monkeypatch.setattr(db, "connect", down)
    r = send(a, a.conn["key"], "logs", body("logs", log()))
    assert r.status_code == 503 and r.headers["retry-after"] and "gone" not in r.text
    monkeypatch.setattr(db, "connect", real)
    assert send(a, a.conn["key"], "logs", body("logs", log("again"))).status_code == 200
    f, = a.get("/api/telemetry/overview").json()["failures"]
    assert (f["reason"], f["count"]) == ("storage_not_available", 1)


def test_limits(two, monkeypatch):
    a, b = two
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_SERIES", "3")
    r = send(a, a.conn["key"], "metrics", body("metrics", *[gauge(1, user=str(i)) for i in range(5)])).json()["partialSuccess"]
    assert r["rejectedDataPoints"] == "2" and "too_many_series" in r["errorMessage"]
    assert send(a, a.conn["key"], "metrics", body("metrics", gauge(2, user="0"))).json() == {}  # a known series goes on
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_RECORDS", "4")
    assert send(a, a.conn["key"], "logs", body("logs", log())).status_code == 507
    assert a.get("/api/telemetry/overview").json()["full"] and send(b, b.conn["key"], "logs", body("logs", log())).status_code == 200
    monkeypatch.setattr(telemetry_routes, "PER_CONNECTION", 1)
    assert send(b, b.conn["key"], "logs", body("logs", log())).status_code == 429
    assert "too_many_requests" in b.get("/api/telemetry/overview").text


def test_old_telemetry_is_deleted_and_nothing_else(two, test_db_url, monkeypatch):
    a, _ = two
    iid = incident(a)
    send(a, a.conn["key"], "logs", body("logs", log("old event", 40 * 86400), log("new")))  # an old event that arrived now stays
    with db.connect() as conn:
        assert telemetry_store.purge(conn) == 0
    assert len(a.get(f"/api/telemetry/logs?start=2020-01-01").json()["logs"]) == 2
    monkeypatch.setattr(telemetry_store, "retention_days", lambda: -1)
    with db.connect() as conn:
        assert telemetry_store.purge(conn) >= 2  # the tests share one database
    assert a.get("/api/telemetry/logs?minutes=44640").json()["logs"] == [] and iid in a.get("/api/investigate").text and a.get("/api/telemetry/overview").json()["connections"]


# ---------- explorer ----------

def test_log_filters_and_pages(two):
    a, _ = two
    live = connect(a, "production", "live")
    send(a, a.conn["key"], "logs", body("logs", *[log(f"line {i}", i) for i in range(1, 6)], log("disk 100% full_now", 7, severityNumber=17)))
    send(a, live["key"], "logs", body("logs", log("real", 9, severityNumber=13), log("ancient", 7200), service="payments"))

    def texts(q=""):
        r = a.get(f"/api/telemetry/logs?{q}")
        assert r.status_code == 200, r.text
        return [x["text"] for x in r.json()["logs"]]

    assert len(texts()) == 7 and len(texts("minutes=180")) == 8
    assert texts("service=Payments") == texts("environment=production") == texts("source=live") == texts("level=warning") == ["real"]
    assert texts("level=ERROR,CRITICAL") == texts("q=100%25") == texts("q=FULL_") == ["disk 100% full_now"] and texts("q=100_") == []
    first = a.get("/api/telemetry/logs?limit=4").json()
    rest = a.get("/api/telemetry/logs", params={"limit": 4, "before": first["next"]}).json()
    assert [x["text"] for x in first["logs"] + rest["logs"]] == texts() and rest["next"] is None
    for bad in ("level=loud", "start=now", "before=x", "trace_id=1", "start=2026-01-02&end=2026-01-01", "q=%00"):
        assert a.get(f"/api/telemetry/logs?{bad}").status_code == 400, bad


def test_trace_filters(two):
    a, _ = two
    send(a, a.conn["key"], "traces", body("traces", span(ms=50)))
    send(a, a.conn["key"], "traces", body("traces", span(tid="d" * 32, ms=900, status={"code": 2}), service="payments"))

    def ids(q=""):
        return [t["traceId"][0] for t in a.get(f"/api/telemetry/traces?{q}").json()["traces"]]

    assert sorted(ids()) == ["a", "d"] and ids("errors=true") == ids("min_ms=500") == ids("service=payments") == ["d"] and ids("q=nothing") == []


def test_secrets_are_hidden_before_anything_is_stored(two, test_db_url):
    a, _ = two
    send(a, a.conn["key"], "logs", body("logs", log("password=hunter2222", attributes=attrs(token="hunter2222")), api_key="hunter2222"))
    send(a, a.conn["key"], "logs", body("logs", log("nothing secret")))
    plain, hidden = a.get("/api/telemetry/logs").json()["logs"]
    r = a.get(f"/api/telemetry/records/{hidden['id']}")
    assert r.json()["secretsHidden"] and "secrets_hidden" in hidden["issues"] and r.json()["received"]["record"]["severityNumber"] == 9
    assert not a.get(f"/api/telemetry/records/{plain['id']}").json()["secretsHidden"] and plain["issues"] == []
    assert a.get("/api/telemetry/logs?q=hunter").json()["logs"] == []
    with psycopg.connect(test_db_url) as conn:
        for t in ("records", "sources", "series", "failures"):
            assert "hunter2222" not in str(conn.execute(f"SELECT * FROM telemetry_{t}").fetchall())
