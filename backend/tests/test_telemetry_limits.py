"""The four faults of the pre-deployment audit: memory, storage limits, cleaning and invented keys. Real PostgreSQL."""
import asyncio
import gzip
import json
import random
import secrets
import string
import threading
import time
import tracemalloc

import psycopg
import pytest
from test_telemetry import JSON, body, connect, fresh, gauge, log, send, span, two  # noqa: F401
from test_tenancy import app, person  # noqa: F401

from app import db, guard, otlp, telemetry_routes, telemetry_store


def _in(field, content):
    """A protobuf field that holds bytes."""
    size, n = b"", len(content)
    while n > 127:
        size, n = size + bytes([n & 127 | 128]), n >> 7
    return bytes([field << 3 | 2]) + size + bytes([n]) + content


def usage(url, org):
    """(what the triggers counted, what is really there)"""
    with psycopg.connect(url) as c:
        return (c.execute("SELECT records,bytes FROM telemetry_usage WHERE org_id=%s", (org,)).fetchone() or (0, 0),
                c.execute("SELECT count(*),coalesce(sum(size_bytes),0)::bigint FROM telemetry_records WHERE org_id=%s", (org,)).fetchone())


def make_old(url, org, days=30):
    with psycopg.connect(url) as c:
        c.execute("ALTER TABLE telemetry_records DISABLE TRIGGER telemetry_records_no_update")
        c.execute("UPDATE telemetry_records SET received_at=received_at-%s*interval '1 day' WHERE org_id=%s", (days, org))
        c.execute("ALTER TABLE telemetry_records ENABLE TRIGGER telemetry_records_no_update")


def noise(n):
    return "".join(random.choices(string.ascii_letters + string.digits, k=n))


def zipped(c, key, payload, **h):
    return send(c, key, "logs", gzip.compress(json.dumps(payload).encode()), **{"content-encoding": "gzip"} | h)


# ---------- 1. memory ----------

def test_the_request_that_stopped_the_api_is_refused(two, test_db_url):
    a, _ = two
    p = body("logs", *[log(f"line {i}") for i in range(10_000)], big="x" * 60_000)
    r = zipped(a, a.conn["key"], p)
    assert r.status_code == 413 and usage(test_db_url, a.org) == ((0, 0), (0, 0))  # all or nothing
    assert a.get("/api/telemetry/overview").json()["failures"][0]["reason"] == "request_expands_too_much"
    assert send(a, a.conn["key"], "logs", body("logs", log("still here"))).status_code == 200


@pytest.mark.parametrize("name,signal,wire,mime", [
    ("empty lists", "logs", b'{"resourceLogs":[' + b"[]," * 400_000 + b"[]]}", JSON),
    ("empty objects", "traces", b'{"resourceSpans":[' + b"{}," * 400_000 + b"{}]}", JSON),
    ("empty protobuf messages", "logs", b"\x0a\x00" * 400_000, "application/x-protobuf"),
    ("a packed list of small numbers", "metrics", _in(1, _in(2, _in(2, _in(1, b"m") + _in(10, _in(1, _in(8, _in(2, b"\x01" * 3_900_000))))))), "application/x-protobuf"),
    ("the same list, not packed", "metrics", _in(1, _in(2, _in(2, _in(1, b"m") + _in(10, _in(1, _in(8, b"\x10\x01" * 1_000_000)))))), "application/x-protobuf"),
])
def test_small_requests_with_very_many_parts_are_refused_before_they_are_built(two, name, signal, wire, mime):
    a, _ = two
    r = send(a, a.conn["key"], signal, gzip.compress(wire), **{"content-type": mime, "content-encoding": "gzip"})
    assert r.status_code == 413 and a.get("/api/telemetry/overview").json()["failures"][0]["reason"] == "request_too_complex", name
    tracemalloc.start()
    with pytest.raises(otlp.TooLarge):
        otlp.decode(signal, wire, mime == JSON)
    assert tracemalloc.get_traced_memory()[1] < 60_000_000
    tracemalloc.stop()


@pytest.mark.parametrize("wire", [b"\x0a\xff\xff\x03", b"\x0a", b"\x0b", b"\xff" * 20, b"\x0a\x05\x0a\x09", b"\x09\x01"])
def test_broken_protobuf_is_refused(wire):
    with pytest.raises(otlp.Malformed):
        otlp.decode("logs", wire, False)


def test_one_large_record_does_not_stop_the_others(two):
    a, _ = two
    r = zipped(a, a.conn["key"], body("logs", log("good"), log("x" * 70_000), log("\u00e4" * 33_000)))  # the limit counts bytes, not characters
    assert r.json()["partialSuccess"] == {"rejectedLogRecords": "2", "errorMessage": "refused: record_too_large"}


def test_a_long_request_is_refused_without_reading_it(two):
    a, _ = two
    assert send(a, a.conn["key"], "logs", b"{}", **{"content-length": str(telemetry_routes.MAX_PACKED + 1)}).status_code == 413


def test_something_after_the_gzip_end_is_not_lost_silently(two):
    a, _ = two
    z = gzip.compress(json.dumps(body("logs", log())).encode())
    assert send(a, a.conn["key"], "logs", z + z, **{"content-encoding": "gzip"}).status_code == 400


def test_a_large_request_is_stored_in_parts_and_completely(two, test_db_url):
    a, _ = two
    p = body("logs", *[log(f"line {i}") for i in range(4500)])
    assert zipped(a, a.conn["key"], p).json() == {} and zipped(a, a.conn["key"], p).json() == {}
    k = a.get("/api/telemetry/overview").json()["services"][0]["kinds"]["log"]
    assert (k["stored"], k["duplicates"]) == (4500, 4500) and usage(test_db_url, a.org)[1][0] == 4500


def test_a_request_that_fails_late_stores_nothing(two, test_db_url, monkeypatch):
    a, _ = two
    monkeypatch.setattr(otlp, "BATCH_ROWS", 10)
    real, calls = telemetry_store.save, []

    def save(*x):
        calls.append(1)
        if len(calls) == 3:
            raise psycopg.OperationalError("gone")
        return real(*x)

    monkeypatch.setattr(telemetry_store, "save", save)
    p = body("logs", *[log(f"line {i}") for i in range(40)])
    assert send(a, a.conn["key"], "logs", p).status_code == 503 and usage(test_db_url, a.org) == ((0, 0), (0, 0))
    assert send(a, a.conn["key"], "logs", p).status_code == 200 and usage(test_db_url, a.org)[1][0] == 40


def test_too_many_requests_at_once_are_told_to_come_back(two, monkeypatch):
    a, b = two
    with monkeypatch.context() as m:
        m.setitem(telemetry_routes._open, a.org, telemetry_routes.OPEN_PER_COMPANY)
        r = send(a, a.conn["key"], "logs", body("logs", log()))
        assert r.status_code == 429 and r.headers["retry-after"] == "1"
        assert send(b, b.conn["key"], "logs", body("logs", log())).status_code == 200  # another company is not affected
        m.setitem(telemetry_routes._open, "others", telemetry_routes.OPEN)
        assert send(b, b.conn["key"], "logs", body("logs", log())).status_code == 503
    assert send(a, a.conn["key"], "logs", body("logs", log())).status_code == 200 and not telemetry_routes._open


def test_a_sender_that_stops_halfway_gives_its_place_back(two, app, monkeypatch):  # noqa: F811
    a, _ = two
    monkeypatch.setattr(telemetry_routes, "READ_S", 0.2)

    async def run():
        async def receive():
            await asyncio.sleep(30)

        sent = []

        async def out(m):
            sent.append(m)

        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": "/api/otlp/v1/logs", "raw_path": b"/api/otlp/v1/logs", "query_string": b"", "scheme": "http", "server": ("t", 80), "client": ("t", 1),
                   "headers": [(b"authorization", f"Bearer {a.conn['key']}".encode()), (b"content-type", b"application/json")]}, receive, out)
        return sent[0]["status"]

    assert asyncio.run(run()) == 408 and not telemetry_routes._open


# ---------- 2. storage limits ----------

def test_the_record_limit_holds_exactly(two, test_db_url, monkeypatch):
    a, b = two
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_RECORDS", "1000")
    first = body("logs", *[log(f"first {i}") for i in range(700)])
    assert zipped(a, a.conn["key"], first).json() == {}
    r = zipped(a, a.conn["key"], body("logs", *[log(f"second {i}") for i in range(700)]))
    assert r.json()["partialSuccess"] == {"rejectedLogRecords": "400", "errorMessage": "refused: storage_full"}
    for i in range(4):
        assert zipped(a, a.conn["key"], body("logs", *[log(f"more {i} {n}") for n in range(5000)])).status_code == 507
    counted, real = usage(test_db_url, a.org)
    assert counted == real and real[0] == 1000
    assert zipped(a, a.conn["key"], first).json() == {}  # sent again: known, so not refused
    o = a.get("/api/telemetry/overview").json()
    assert o["full"] and o["usage"]["records"] == 1000 and {"storage_full"} == {f["reason"] for f in o["failures"]}
    assert send(b, b.conn["key"], "logs", body("logs", log())).status_code == 200 and not b.get("/api/telemetry/overview").json()["full"]


def test_the_byte_limit_holds(two, test_db_url, monkeypatch):
    a, _ = two
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_MB", "1")
    codes = [zipped(a, a.conn["key"], body("logs", *[log(f"{i} {n} {noise(20_000)}") for n in range(30)])).status_code for i in range(4)]
    counted, real = usage(test_db_url, a.org)
    assert codes[0] == 200 and codes[-1] == 507 and counted == real and 900_000 < real[1] <= 1_000_000


def test_the_limits_hold_when_many_senders_write_at_once(two, test_db_url, monkeypatch):
    """Straight to the storage, because the API lets only one request in at a time. This is what several servers would do."""
    a, _ = two
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_RECORDS", "1000")
    conns = [a.conn] + [connect(a, f"env{i}") for i in range(7)]
    go, results, errors = threading.Barrier(8), [], []

    def sender(k, c):
        try:
            go.wait()
            for i in range(4):
                data = json.loads(json.dumps(body("logs", *[log(f"{k} {i} {n}") for n in range(100)])))
                with db.connect() as conn:
                    row = telemetry_store.lock_connection(conn, c["key"])
                    for rows, refused in otlp.batches("logs", data, row, otlp.datetime.now(otlp.timezone.utc)):
                        results.append(telemetry_store.save(conn, row, "log", rows, refused)["stored"])
        except Exception as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=sender, args=x) for x in enumerate(conns)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    counted, real = usage(test_db_url, a.org)
    assert not errors and sum(results) == real[0] == 1000 and counted == real  # 3200 were sent


def test_all_companies_together_have_a_limit(two, test_db_url, monkeypatch):
    a, b = two
    with psycopg.connect(test_db_url) as c:
        before = int(c.execute("SELECT coalesce(sum(bytes),0) FROM telemetry_usage").fetchone()[0])
    monkeypatch.setattr(telemetry_store, "total_bytes", lambda: before + 100_000)
    assert send(a, a.conn["key"], "logs", body("logs", *[log(noise(5000)) for _ in range(30)])).json()["partialSuccess"]["errorMessage"] == "refused: storage_shared_full"
    assert send(b, b.conn["key"], "logs", body("logs", *[log(noise(5000)) for _ in range(3)])).status_code == 507
    with psycopg.connect(test_db_url) as c:
        assert c.execute("SELECT sum(bytes) FROM telemetry_usage").fetchone()[0] <= before + 100_000


def test_names_cannot_be_used_to_get_around_the_limits(two, monkeypatch):
    a, _ = two
    monkeypatch.setattr(telemetry_store, "MAX_SERVICES", 3)
    for i in range(3):
        assert send(a, a.conn["key"], "logs", body("logs", log(), service=f"s{i}")).json() == {}
    assert "too_many_services" in send(a, a.conn["key"], "logs", body("logs", log(), service="s4")).text
    r = send(a, a.conn["key"], "metrics", body("metrics", gauge(1, **{f"k{i}": "v" * 250 for i in range(10)}), service="s1"))
    assert "labels_too_large" in r.text


def test_deleting_a_company_deletes_its_telemetry(two, test_db_url):
    a, b = two
    for c in two:
        send(c, c.conn["key"], "logs", body("logs", log()))
        send(c, c.conn["key"], "metrics", body("metrics", gauge(1)))
    with psycopg.connect(test_db_url) as c:
        c.execute("ALTER TABLE audit_log DISABLE TRIGGER USER")  # undone below; the audit log keeps its company; only the telemetry part is of interest here
        c.execute("DELETE FROM audit_log WHERE org_id=%s", (a.org,))
        c.execute("DELETE FROM organizations WHERE id=%s", (a.org,))
        for t in ("connections", "records", "series", "sources", "usage"):
            assert c.execute(f"SELECT count(*) FROM telemetry_{t} WHERE org_id=%s", (a.org,)).fetchone()[0] == 0, t
        c.rollback()
    assert usage(test_db_url, b.org)[0][0] == 2


def test_the_database_refuses_side_rows_of_another_company(two, test_db_url):
    a, b = two
    with psycopg.connect(test_db_url) as c:
        for sql in ("INSERT INTO telemetry_series (connection_id,org_id,series,service,name,type,unit,labels) VALUES (%s,%s,'s','s','n','gauge','','{}')", "INSERT INTO telemetry_sources (connection_id,org_id,service,kind) VALUES (%s,%s,'s','log')",
                    "INSERT INTO telemetry_failures (connection_id,org_id,hour,kind,reason,count) VALUES (%s,%s,now(),'log','x',1)"):
            with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
                c.execute(sql, (a.conn["id"], b.org))


# ---------- 3. cleaning ----------

def test_a_full_company_with_only_expired_records_recovers_by_itself(two, test_db_url, monkeypatch):
    a, _ = two
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_RECORDS", "100")
    assert send(a, a.conn["key"], "logs", body("logs", *[log(f"{i}") for i in range(100)])).json() == {}
    assert send(a, a.conn["key"], "logs", body("logs", log("no room"))).status_code == 507
    make_old(test_db_url, a.org)
    assert send(a, a.conn["key"], "logs", body("logs", log("room again"))).json() == {}
    assert usage(test_db_url, a.org)[0] == usage(test_db_url, a.org)[1] and usage(test_db_url, a.org)[1][0] == 1


def test_cleaning_needs_no_incoming_data(two, test_db_url, monkeypatch):
    a, b = two
    monkeypatch.setattr(telemetry_store, "PURGE_ROWS", 7)  # several steps
    for c in two:
        send(c, c.conn["key"], "logs", body("logs", *[log(f"{i}") for i in range(30)]))
    make_old(test_db_url, a.org)
    monkeypatch.setattr(telemetry_routes, "CLEAN_FIRST_S", 0)

    async def for_a_moment():
        t = asyncio.create_task(telemetry_routes.clean_forever())
        await asyncio.sleep(1.5)
        t.cancel()

    asyncio.run(for_a_moment())
    assert usage(test_db_url, a.org) == ((0, 0), (0, 0)) and usage(test_db_url, b.org)[0][0] == 30
    o = a.get("/api/telemetry/overview").json()
    assert o["cleaning"]["lastAt"] and not o["cleaning"]["failed"] and o["connections"][0]["lastReceivedAt"]


def test_failed_cleaning_is_reported_and_tried_again(two, test_db_url, monkeypatch):
    a, _ = two
    send(a, a.conn["key"], "logs", body("logs", log()))
    make_old(test_db_url, a.org)
    real, tries = telemetry_store.purge, []

    def flaky(*x):
        tries.append(1)
        if len(tries) < 3:
            raise psycopg.OperationalError("gone") if len(tries) == 1 else RuntimeError("anything")
        return real(*x)

    monkeypatch.setattr(telemetry_store, "purge", flaky)
    assert telemetry_routes._clean() is False and a.get("/api/telemetry/overview").json()["cleaning"]["failed"]
    assert send(a, a.conn["key"], "logs", body("logs", log("intake goes on"))).status_code == 200
    monkeypatch.setattr(telemetry_routes, "CLEAN_FIRST_S", 0)
    monkeypatch.setattr(telemetry_routes, "CLEAN_RETRY_S", 0.05)

    async def for_a_moment():
        t = asyncio.create_task(telemetry_routes.clean_forever())
        await asyncio.sleep(1)
        t.cancel()

    asyncio.run(for_a_moment())
    assert len(tries) >= 3 and usage(test_db_url, a.org)[1][0] == 1 and not a.get("/api/telemetry/overview").json()["cleaning"]["failed"]


# ---------- 4. invented keys ----------

def test_1500_invented_keys_do_not_stop_a_real_sender(two, monkeypatch):
    a, b = two
    loads, real = [], telemetry_store.all_keys
    monkeypatch.setattr(telemetry_store, "all_keys", lambda c: loads.append(1) or real(c))
    t, codes = time.monotonic(), []
    for i in range(1500):
        ip = "9.9.9.9" if i % 2 else f"10.{i // 250}.{i % 250}.1"  # one address, and addresses that change every time
        codes.append(send(a, "aegis_it_" + secrets.token_urlsafe(32), "logs", b"{}", **{"x-forwarded-for": ip}).status_code)
        if i % 300 == 299:
            for c in two:
                assert send(c, c.conn["key"], "logs", body("logs", log(f"{i}")), **{"x-forwarded-for": "9.9.9.9"}).status_code == 200  # even from the address of the attacker
    assert set(codes) == {401, 429} and codes.count(429) == 750 - telemetry_routes.BAD_KEYS
    assert len(loads) <= 2 + (time.monotonic() - t) / telemetry_routes._Keys.AGAIN_S  # not one query per invented key
    assert len(a.get("/api/telemetry/logs").json()["logs"]) == 5
    assert not any("9.9.9.9" in k or "10.1." in k for k in guard.limiter._hits)  # nothing of this in the limiter that protects signing in


def test_invented_keys_while_the_database_is_down_do_not_pile_up(two, monkeypatch):
    a, _ = two
    tries = []

    def down(*_):
        tries.append(1)
        raise psycopg.OperationalError("gone")

    monkeypatch.setattr(db, "read", down)
    telemetry_routes.keys.forget()
    assert {send(a, "aegis_it_" + secrets.token_urlsafe(32), "logs", b"{}").status_code for _ in range(20)} == {503} and len(tries) <= 2


def test_one_company_cannot_use_up_the_requests_of_another(two, monkeypatch):
    a, b = two
    monkeypatch.setattr(telemetry_routes, "PER_COMPANY", 5)
    second = connect(a, "other")
    codes = [send(a, k, "logs", body("logs", log(str(i)))).status_code for i in range(4) for k in (a.conn["key"], second["key"])]
    assert codes == [200] * 5 + [429] * 3 and send(b, b.conn["key"], "logs", body("logs", log())).status_code == 200


def test_the_memory_of_the_rate_limiter_is_limited(monkeypatch):
    r = guard.RateLimiter()
    monkeypatch.setattr(r, "MAX_KEYS", 100)
    assert [r.check("known", 2) for _ in range(3)][:2] == [0, 0]
    for i in range(1000):
        r.check(f"v:{i}", 5)
    assert len(r._hits) <= 101 and r.check("known", 2) > 0  # an old key keeps its limit
    assert r.check("v:5000", 5) > 0  # new ones share a limit; they do not go free
    now = time.monotonic()
    monkeypatch.setattr(guard.time, "monotonic", lambda: now + 120)
    assert r.check("later", 1) == 0 and list(r._hits) == ["later"]


# ---------- keys ----------

def test_replacing_a_key(two, app, test_db_url):  # noqa: F811
    from test_tenancy import join
    a, b = two
    old = a.conn["key"]
    send(a, old, "logs", body("logs", log("before")))
    url = f"/api/telemetry/connections/{a.conn['id']}/key"
    assert b.post(url).status_code == 404 and join(app, a, "sre", "sre").post(url).status_code == 403
    new = a.post(url).json()["key"]
    assert new != old and send(a, old, "logs", body("logs", log("old key"))).status_code == 401
    assert send(a, new, "logs", body("logs", log("after"))).status_code == 200
    assert {r["text"] for r in a.get("/api/telemetry/logs").json()["logs"]} == {"before", "after"}
    o = a.get("/api/telemetry/overview").json()["connections"]
    assert len(o) == 1 and o[0]["keyHint"] == new[-4:] and o[0]["keyChangedAt"] > o[0]["createdAt"]
    with psycopg.connect(test_db_url) as c:
        entry = c.execute("SELECT detail FROM audit_log WHERE org_id=%s AND action='telemetry_key_replaced'", (a.org,)).fetchone()[0]
    assert new[-4:] in entry and new not in entry
    a.delete(f"/api/telemetry/connections/{a.conn['id']}")
    assert a.post(url).status_code == 404


def test_a_key_revoked_on_another_server_stops_too(two, test_db_url):
    a, _ = two
    assert send(a, a.conn["key"], "logs", body("logs", log())).status_code == 200  # now this server knows the key
    with psycopg.connect(test_db_url) as c:
        c.execute("UPDATE telemetry_connections SET revoked_at=now() WHERE id=%s", (a.conn["id"],))
    assert send(a, a.conn["key"], "logs", body("logs", log("late"))).status_code == 401
    assert len(a.get("/api/telemetry/logs").json()["logs"]) == 1


def test_a_broken_resource_is_worked_out_once(monkeypatch):
    calls, real = [], otlp.clean
    monkeypatch.setattr(otlp, "clean", lambda v, *x: calls.append(1) or real(v, *x))
    deep: dict = {}
    for _ in range(40):
        deep = {"a": deep}
    data = {"resourceLogs": [{"resource": deep, "scopeLogs": [{"logRecords": [{"body": {"stringValue": "x"}}] * 500}]}]}
    rows, refused = otlp.normalize_all("logs", data, {"org_id": "o", "environment": "production"}, otlp.datetime.now(otlp.timezone.utc))
    assert not rows and {r for r, _ in refused} == {"too_deep"} and len(refused) == 500 and len(calls) < 100


@pytest.mark.parametrize("extra", [{"name": "x" * 2_000_000}, {f"a{i}": "v" for i in range(100_000)}, {**{f"a{i}": "v" for i in range(100_000)}, "z": json.loads('{"a":' * 60 + "1" + "}" * 60)}])
@pytest.mark.parametrize("signal", ["logs", "metrics"])
def test_a_large_part_that_belongs_to_many_records_is_not_worked_on_for_each(signal, extra):
    if signal == "logs":
        data = {"resourceLogs": [{"scopeLogs": [{"scope": extra, "logRecords": [{"body": {"stringValue": "x"}}] * 10_000}]}]}
    else:
        data = {"resourceMetrics": [{"scopeMetrics": [{"metrics": [{"description": extra.get("name", ""), **extra, "name": "m", "gauge": {"dataPoints": [{"asDouble": 1}] * 10_000}}]}]}]}
    t = time.process_time()
    with pytest.raises(otlp.TooLarge):
        otlp.normalize_all(signal, data, {"org_id": "o", "environment": "production"}, otlp.datetime.now(otlp.timezone.utc))
    assert time.process_time() - t < 3  # before: minutes
