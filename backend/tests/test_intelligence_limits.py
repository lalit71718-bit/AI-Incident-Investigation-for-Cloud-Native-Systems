"""Limits that hold for all servers together, and the room for saved evidence. Separate server processes, one real PostgreSQL."""
import json
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx
import psycopg
import pytest
from telemetry_data import log, moment, put, reported, run
from test_telemetry import connect, fresh, two  # noqa: F401
from test_tenancy import app, incident  # noqa: F401

from app import config, db
from app.intelligence import leases, retrieval, snapshots
from app.intelligence import run as runs
from app.intelligence.errors import RunError

BACKEND = Path(__file__).resolve().parent.parent

STARTS = """
import json, sys, threading, time
from app.intelligence import leases
from app.intelligence.errors import RunError
from app import db
org, ids, at = sys.argv[1], sys.argv[2].split(","), float(sys.argv[3])
with db.read() as c: c.execute("SELECT 1")
out, gate = [], threading.Barrier(len(ids))
def one(i):
    gate.wait()
    time.sleep(max(0, at - time.time()))
    try: out.append(["ok", leases.take(org, i)])
    except RunError as e: out.append([e.code, None])
t = [threading.Thread(target=one, args=(i,)) for i in ids]
[x.start() for x in t]; [x.join() for x in t]
print(json.dumps(out))
"""


def environment(url, **more):
    return os.environ | {"DATABASE_URL": url, "PYTHONPATH": str(BACKEND), "AEGIS_REQUIRE_AUTH": "1", "GEMINI_API_KEY": "", "PYTHONDONTWRITEBYTECODE": "1"} | more


@pytest.fixture()
def shop(two, test_db_url):  # noqa: F811
    a, b = two
    a.url = test_db_url
    with psycopg.connect(test_db_url) as c:  # the tests share one database, and these tables count for all companies
        c.execute("ALTER TABLE investigation_snapshots DISABLE TRIGGER USER; DELETE FROM investigation_snapshots; ALTER TABLE investigation_snapshots ENABLE TRIGGER USER; DELETE FROM run_leases; DELETE FROM run_quota")
    a.start, a.end = moment(60), moment(50)
    put(test_db_url, a.org, a.conn["id"], [log("orders", a.start)])
    a.new = lambda c=a: reported(c, a.start, a.end)
    a.sql = lambda q, *p: _sql(test_db_url, q, p)
    return a, b


def _sql(url, q, p):
    with psycopg.connect(url, autocommit=True) as c:
        r = c.execute(q, p)
        return r.fetchall() if r.description else None


def used(a, org=None):
    r = a.sql("SELECT cardinality(starts) FROM run_quota WHERE org_id=%s", org or a.org)
    return r[0][0] if r else 0


def fill(a, n, org=None, minutes=30):
    a.sql("INSERT INTO run_quota VALUES (%s, array_fill(clock_timestamp() - make_interval(mins => %s), ARRAY[%s])) ON CONFLICT (org_id) DO UPDATE SET starts=EXCLUDED.starts", org or a.org, minutes, n)


def nothing_left(a, iid):
    return a.sql("SELECT (SELECT count(*) FROM run_leases WHERE incident_id=%s), (SELECT count(*) FROM investigations WHERE incident_id=%s), (SELECT count(*) FROM investigation_snapshots WHERE incident_id=%s)", iid, iid, iid)[0]


def from_two_processes(a, per_process):
    at = time.time() + 3
    ps = [subprocess.Popen([sys.executable, "-c", STARTS, a.org, ",".join(ids), str(at)], env=environment(a.url), stdout=subprocess.PIPE, text=True) for ids in per_process]
    return [x for p in ps for x in json.loads(p.communicate(timeout=60)[0])]


# ---------- starting at the same time ----------

def test_fifty_starts_from_two_processes_with_one_run_left(shop):
    a, _ = shop
    ids = [a.new() for _ in range(50)]
    fill(a, 29)
    got = from_two_processes(a, (ids[:25], ids[25:]))
    assert sorted(x[0] for x in got) == ["hourly_limit"] * 49 + ["ok"]
    assert used(a) == 30 and a.sql("SELECT count(*) FROM run_leases")[0][0] == 1  # a refused start leaves no lease


def test_twenty_starts_of_one_incident_from_two_processes(shop):
    a, _ = shop
    iid = a.new()
    got = from_two_processes(a, ([iid] * 10, [iid] * 10))
    assert sorted(x[0] for x in got) == ["already_running"] * 19 + ["ok"]
    assert used(a) == 1


def test_a_company_at_its_limit_does_not_stop_another(shop):
    a, b = shop
    fill(a, 30)
    r = run(a, iid := a.new())
    assert r.status_code == 429 and r.json()["code"] == "hourly_limit" and 1700 < int(r.headers["retry-after"]) <= 1801 and "30 min" in r.json()["error"]
    assert nothing_left(a, iid) == (0, 0, 0) and used(a) == 30
    assert run(b, a.new(b)).status_code == 200 and used(a, b.org) == 1


def test_the_hour_moves_with_the_clock_of_the_database(shop):
    a, _ = shop
    a.sql("INSERT INTO run_quota VALUES (%s, array_fill(clock_timestamp() - interval '60 minutes 1 second', ARRAY[5]) || array_fill(clock_timestamp() - interval '59 minutes 50 seconds', ARRAY[29]))", a.org)
    assert run(a, a.new()).status_code == 200 and used(a) == 30       # the five old ones are gone
    r = run(a, a.new())
    assert r.status_code == 429 and int(r.headers["retry-after"]) <= 11  # when the oldest of the 30 leaves


def test_every_started_run_counts_and_a_refused_one_does_not(shop, monkeypatch):
    a, _ = shop
    iid = a.new()
    monkeypatch.setattr(retrieval, "MAX_ROWS", 0)
    assert run(a, iid).status_code == 409 and used(a) == 1
    token = leases.take(a.org, iid)
    assert used(a) == 2
    assert run(a, iid).json()["code"] == "already_running" and used(a) == 2
    leases.give_back(a.org, iid, token)


# ---------- tokens and expiry ----------

def expire(a, iid):
    a.sql("UPDATE run_leases SET acquired_at=acquired_at - interval '61 seconds', expires_at=expires_at - interval '61 seconds' WHERE incident_id=%s", iid)


def test_only_the_holder_can_release_or_save(shop):
    a, b = shop
    iid = a.new()
    token = leases.take(a.org, iid)
    leases.give_back(a.org, iid, "11111111-1111-1111-1111-111111111111")
    leases.give_back(b.org, iid, token)
    assert a.sql("SELECT token::text, round(extract(epoch FROM expires_at - acquired_at), 1) FROM run_leases")[0] == (token, 60)
    for org, t in ((a.org, "11111111-1111-1111-1111-111111111111"), (b.org, token)):
        with pytest.raises(RunError) as e, db.connect() as c:
            leases.hold(c, org, iid, t)
        assert e.value.code == "lease_lost"
    with db.connect() as c:
        leases.hold(c, a.org, iid, token)
    expire(a, iid)
    with pytest.raises(RunError), db.connect() as c:  # its own token, but too late
        leases.hold(c, a.org, iid, token)
    leases.give_back(a.org, iid, token)
    assert nothing_left(a, iid)[0] == 0


def test_another_company_cannot_take_a_lease_even_when_it_ended(shop):
    a, b = shop
    iid = a.new()
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        leases.take(b.org, iid)
    leases.take(a.org, iid)
    expire(a, iid)
    with pytest.raises(RunError):
        leases.take(b.org, iid)
    assert used(a, b.org) == 0


def test_an_old_run_that_ends_after_the_takeover_saves_nothing(shop, monkeypatch):
    a, _ = shop
    iid, new = a.new(), []
    real = retrieval.read

    def slow(*x):
        e = real(*x)
        if not new:
            expire(a, iid)
            new.append(leases.take(a.org, iid))  # another server takes over
        return e

    monkeypatch.setattr(retrieval, "read", slow)
    r = run(a, iid)
    assert r.status_code == 409 and r.json()["code"] == "lease_lost"
    assert nothing_left(a, iid) == (1, 0, 0) and a.sql("SELECT token::text FROM run_leases")[0][0] == new[0]  # the new run is undisturbed
    leases.give_back(a.org, iid, new[0])
    assert run(a, iid).status_code == 200


# ---------- failure and cleaning up ----------

def test_the_lease_is_free_after_success_and_after_every_failure(shop, monkeypatch, caplog):
    a, _ = shop
    iid = a.new()
    assert run(a, iid).status_code == 200 and nothing_left(a, iid) == (0, 1, 1)
    with monkeypatch.context() as m:
        m.setattr(runs, "_result", lambda e, *x: {}[e.log_lines[0].text])  # an error whose own text quotes telemetry
        r = run(a, iid)
    assert r.status_code == 500 and "error " + r.json()["errorId"] in r.json()["error"] and "KeyError" not in r.text and "boom" not in r.text
    assert "KeyError" in caplog.text and "boom 17" not in caplog.text
    with monkeypatch.context() as m:
        m.setattr(snapshots, "save", lambda *x: 1 / 0)  # after the investigation was written, in the same transaction
        assert run(a, iid).status_code == 500
    with monkeypatch.context() as m:
        m.setattr(runs, "RUN_S", 0)
        assert run(a, iid).json()["code"] == "too_slow"
    assert nothing_left(a, iid) == (0, 1, 1) and used(a) == 4
    assert a.get(f"/api/audit/export?incidentId={iid}").text.count("investigation_failed") == 3


def test_a_failed_run_changes_no_approval(shop, monkeypatch):
    a, _ = shop
    iid = a.new()
    run(a, iid)
    assert a.post("/api/decisions", json={"incidentId": iid, "action": "correct", "correction": {"service": "orders", "cause": "x"}}).json()["state"] == "corrected"
    monkeypatch.setattr(retrieval, "MAX_ROWS", 0)
    run(a, iid)
    assert a.get(f"/api/decisions?incidentId={iid}").json()["state"] == "corrected"


def test_no_run_without_the_database(shop, monkeypatch):
    a, _ = shop
    ctx = type("C", (), {"org_id": a.org, "email": "x"})
    incident_ = {"id": a.new(), "scope": {"startedAt": a.start, "endedAt": a.end, "environment": "staging", "source": "synthetic"}}

    def down(*x, **k):
        raise psycopg.OperationalError("no connection to db-host-17")

    with monkeypatch.context() as m:
        m.setattr(leases.db, "connect", down)
        with pytest.raises(RunError) as e:
            runs.Run(ctx, incident_).work()
    assert e.value.code == "storage_unavailable" and "db-host" not in e.value.message and used(a) == 0
    assert runs._turn.acquire(blocking=False)  # the place in this server is free again
    runs._turn.release()


def test_one_run_at_a_time_in_one_server(shop, monkeypatch):
    a, _ = shop
    monkeypatch.setattr(runs, "WAIT_S", 0.5)
    iid = a.new()
    ids = [a.new() for _ in range(8)]
    assert runs._turn.acquire(blocking=False)
    with ThreadPoolExecutor(8) as pool:
        try:
            r = run(a, iid)
            assert r.status_code == 503 and r.json()["code"] == "busy" and used(a) == 0 and nothing_left(a, iid)[0] == 0
            monkeypatch.setattr(runs, "WAIT_S", 60)
            f = [pool.submit(run, a, i) for i in ids]
            refused = [x.result().json()["code"] for _, x in zip(range(4), as_completed(f))]  # these are told at once
            assert refused == ["busy"] * 4 and used(a) == 0
        finally:
            runs._turn.release()
        assert sorted(x.result().status_code for x in f) == [200] * 4 + [503] * 4  # the other four had waited for their turn


def test_no_connection_is_held_while_calculating(shop, monkeypatch):
    a, _ = shop
    seen, real = [], runs._result

    def look(*x):
        seen.append(a.sql("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND state LIKE 'idle in transaction%%'")[0][0])
        return real(*x)

    monkeypatch.setattr(runs, "_result", look)
    assert run(a, a.new()).status_code == 200 and seen == [0]


# ---------- real servers ----------

@pytest.fixture()
def servers(shop):
    """Two AEGIS servers in their own processes, with the session of company A."""
    a, _ = shop
    ps = []
    for _ in range(2):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)], env=environment(a.url, AEGIS_DATA_DIR="/nonexistent"), cwd=BACKEND, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        c = httpx.Client(base_url=f"http://127.0.0.1:{port}", cookies=dict(a.cookies), timeout=60, trust_env=False)
        c.process = p
        ps.append(c)
        for _ in range(100):
            try:
                if c.get("/api/health").status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.1)
    yield ps
    for c in ps:
        c.process.kill()
        c.process.wait()


def held(a, iid, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if nothing_left(a, iid)[0]:
            return True
        time.sleep(0.02)
    return False


def test_two_servers_and_one_incident(shop, servers):
    a, _ = shop
    iid = a.new()
    with psycopg.connect(a.url) as lock:
        lock.execute("LOCK TABLE telemetry_records IN ACCESS EXCLUSIVE MODE")  # holds the first run in the middle
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(run, servers[0], iid)
            assert held(a, iid)
            r = run(servers[1], iid)
            assert r.status_code == 409 and r.json()["error"] == "This incident is already being investigated."
            s = servers[1].post("/api/investigate?stream=1", json={"incidentId": iid})
            assert s.status_code == 409 and s.json()["code"] == "already_running"
            lock.rollback()
            assert first.result().status_code == 200
    assert run(servers[1], iid).status_code == 200 and used(a) == 2 and nothing_left(a, iid) == (0, 2, 2)


def test_a_killed_server_keeps_its_lease_for_sixty_seconds(shop, servers):
    a, _ = shop
    iid = a.new()
    with psycopg.connect(a.url) as lock:
        lock.execute("LOCK TABLE telemetry_records IN ACCESS EXCLUSIVE MODE")
        with ThreadPoolExecutor(1) as pool:
            f = pool.submit(run, servers[0], iid)
            assert held(a, iid)
            servers[0].process.kill()
            with pytest.raises(httpx.TransportError):
                f.result()
        lock.rollback()
    assert nothing_left(a, iid) == (1, 0, 0) and run(servers[1], iid).json()["code"] == "already_running"
    back = lambda s: a.sql("UPDATE run_leases SET expires_at=acquired_at + interval '60 seconds' - make_interval(secs => %s) WHERE incident_id=%s", s, iid)
    left = float(a.sql("SELECT extract(epoch FROM expires_at - clock_timestamp()) FROM run_leases")[0][0])
    assert 50 < left <= 60
    back(left - 2)  # moves the end to two seconds from now
    assert run(servers[1], iid).json()["code"] == "already_running"
    time.sleep(2.3)
    assert run(servers[1], iid).status_code == 200 and nothing_left(a, iid) == (0, 1, 1)


@pytest.mark.parametrize("stream", ["", "?stream=1"])
def test_closing_the_page_stops_the_query_and_frees_the_lease(shop, servers, stream):
    a, _ = shop
    iid = a.new()
    with psycopg.connect(a.url) as lock:
        lock.execute("LOCK TABLE telemetry_records IN ACCESS EXCLUSIVE MODE")
        c = socket.create_connection((servers[0].base_url.host, servers[0].base_url.port))
        body = json.dumps({"incidentId": iid})
        cookie = "; ".join(f"{k}={v}" for k, v in dict(a.cookies).items())
        c.sendall(f"POST /api/investigate{stream} HTTP/1.1\r\nHost: x\r\nCookie: {cookie}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode())
        assert held(a, iid)
        c.close()
        begin = time.monotonic()
        while nothing_left(a, iid)[0] and time.monotonic() - begin < 10:
            time.sleep(0.05)
        assert time.monotonic() - begin < 3  # the query itself could have waited for 5 seconds
        assert a.sql("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND wait_event_type='Lock'")[0][0] == 0
        lock.rollback()
    assert nothing_left(a, iid) == (0, 0, 0)
    assert run(servers[0], iid).status_code == 200


def test_the_stream_shows_the_steps_and_the_result(shop, servers):
    a, _ = shop
    lines = [json.loads(x) for x in servers[0].post("/api/investigate?stream=1", json={"incidentId": a.new()}).text.splitlines()]
    assert [x["type"] for x in lines[:-1]] == ["step"] * (len(lines) - 1) and len(lines) > 3
    assert lines[-1]["type"] == "result" and lines[-1]["result"]["snapshot"]["bytes"] > 0


# ---------- room for saved evidence ----------

def store(a, sizes):
    """Snapshots of exactly these sizes, through the same function as a real run."""
    org, iid = a.org, a.new()
    for n in sizes:
        with db.connect() as c:
            rid = c.execute("INSERT INTO investigations (id,incident_id,org_id,mode,redactions,tokens_approx,latency_ms,steps,hypotheses) VALUES (gen_random_uuid(),%s,%s,'telemetry',0,0,0,'[]','[]') RETURNING id::text", (iid, org)).fetchone()["id"]
            snapshots.save(c, org, iid, rid, "test", moment(), {"x": "a" * (n - 8)})
    return iid


def sizes(monkeypatch, own, shared):
    monkeypatch.setattr(snapshots, "company_limit", lambda: own)
    monkeypatch.setattr(snapshots, "total_limit", lambda: shared)


KB = 1024


def test_one_snapshot_has_a_largest_size(shop):
    a, _ = shop
    store(a, [snapshots.MAX_ONE])
    with pytest.raises(RunError) as e:
        store(a, [snapshots.MAX_ONE + 1])
    assert e.value.code == "snapshot_too_large" and a.sql("SELECT sum(bytes) FROM investigation_snapshots")[0][0] == snapshots.MAX_ONE
    with pytest.raises(RunError):  # bytes, not characters
        with db.connect() as c:
            snapshots.save(c, a.org, "x", "y", "test", moment(), {"x": "é" * (snapshots.MAX_ONE // 2)})


def test_the_limits_are_exact_to_the_byte(shop, monkeypatch):
    a, _ = shop
    sizes(monkeypatch, 1000, 5000)
    store(a, [600, 400])
    with pytest.raises(RunError) as e:
        store(a, [9])
    assert e.value.code == "snapshot_storage_full" and "your company" in e.value.message
    sizes(monkeypatch, 5000, 1000)
    with pytest.raises(RunError) as e:
        store(a, [9])
    assert "this AEGIS server" in e.value.message and "1000" not in e.value.message
    assert a.sql("SELECT count(*), sum(bytes) FROM investigation_snapshots")[0] == (2, 1000)


def test_a_full_store_refuses_before_the_run_and_uses_no_run(shop, monkeypatch):
    a, b = shop
    store(a, [100 * KB])
    iid = a.new()
    sizes(monkeypatch, 356 * KB - 1, 10_000 * KB)  # one byte too little for the largest snapshot
    for stream in ("", "?stream=1"):
        r = a.post(f"/api/investigate{stream}", json={"incidentId": iid})
        assert r.status_code == 409 and r.json()["code"] == "snapshot_storage_full"
    assert used(a) == 0 and nothing_left(a, iid) == (0, 0, 0) and a.get(f"/api/audit/export?incidentId={iid}").text.count("investigation_refused") == 2
    assert run(b, a.new(b)).status_code == 200  # the other company still has its own room
    sizes(monkeypatch, 356 * KB, 10_000 * KB)
    assert run(a, iid).status_code == 200


def test_the_common_limit_says_no_numbers_of_others(shop, monkeypatch):
    a, b = shop
    store(a, [100 * KB])
    sizes(monkeypatch, 1000 * KB, 300 * KB)
    r = run(b, a.new(b))
    assert r.status_code == 409 and r.json()["error"].startswith("The storage of this AEGIS server is full.")
    assert b.get("/api/telemetry/snapshots").json() == {"usedBytes": 0, "allowedBytes": 1000 * KB, "snapshots": 0, "roomForRuns": 0, "serverFull": True, "usedPercent": 0, "level": "full", "message": "The storage of this AEGIS server is full. New telemetry investigations cannot be saved."}


def test_the_store_fills_up_during_the_run(shop, monkeypatch):
    a, _ = shop
    iid, real = a.new(), retrieval.read
    sizes(monkeypatch, 300 * KB, 10_000 * KB)

    def meanwhile(*x):
        store(a, [snapshots.MAX_ONE, 43 * KB])
        return real(*x)

    monkeypatch.setattr(retrieval, "read", meanwhile)
    r = run(a, iid)
    assert r.status_code == 409 and r.json()["code"] == "snapshot_storage_full"
    assert nothing_left(a, iid) == (0, 0, 0) and "investigation_refused" in a.get(f"/api/audit/export?incidentId={iid}").text


SAVE = """
import sys, time, threading
from datetime import datetime, timezone
from app import db
from app.intelligence import snapshots
from app.intelligence.errors import RunError
org, ids, at = sys.argv[1], sys.argv[2].split(","), float(sys.argv[3])
snapshots.company_limit = lambda: 1000
def one(i):
    iid, rid = i.split("|")
    try:
        with db.connect() as c:
            c.execute("SELECT 1").fetchone(); time.sleep(max(0, at - time.time()))
            snapshots.save(c, org, iid, rid, "test", datetime.now(timezone.utc), {"x": "a" * 592}); time.sleep(0.05)
        print("ok")
    except RunError as e: print(e.code)
t = [threading.Thread(target=one, args=(i,)) for i in ids]
[x.start() for x in t]; [x.join() for x in t]
"""


def test_two_servers_save_at_once_when_one_fits(shop):
    """Six saves of 600 bytes from two processes, room for 1000."""
    a, _ = shop
    pairs = []
    for _ in range(6):
        iid = a.new()
        pairs.append(f"{iid}|{a.sql('INSERT INTO investigations (id,incident_id,org_id,mode,redactions,tokens_approx,latency_ms,steps,hypotheses) VALUES (gen_random_uuid(),%s,%s,%s,0,0,0,%s,%s) RETURNING id::text', iid, a.org, 'telemetry', '[]', '[]')[0][0]}")
    at = time.time() + 3
    ps = [subprocess.Popen([sys.executable, "-c", SAVE, a.org, ",".join(p), str(at)], env=environment(a.url), stdout=subprocess.PIPE, text=True) for p in (pairs[:3], pairs[3:])]
    got = " ".join(p.communicate(timeout=60)[0] for p in ps).split()
    assert sorted(got) == ["ok"] + ["snapshot_storage_full"] * 5
    assert a.sql("SELECT count(*), sum(bytes) FROM investigation_snapshots")[0] == (1, 600)


def test_levels(shop, monkeypatch):
    a, _ = shop
    store(a, [100 * KB] * 8)
    level = lambda own: (sizes(monkeypatch, own, 100_000 * KB), a.get("/api/telemetry/snapshots").json())[1]
    x = level(2000 * KB)
    assert (x["level"], x["usedBytes"], x["snapshots"], x["roomForRuns"]) == ("ok", 800 * KB, 8, 4)
    assert level(1056 * KB)["level"] == "ok"
    assert level(1055 * KB)["level"] == "full"
    sizes(monkeypatch, 100_000 * KB, 100_000 * KB)
    store(a, [250 * KB] * 20)
    assert [level(n * KB)["level"] for n in (7250, 7251, 6106, 6105, 6055)] == ["notice", "ok", "notice", "strong-warning", "full"]


def test_a_snapshot_is_never_changed_or_deleted(shop):
    a, _ = shop
    iid = a.new()
    rid = run(a, iid).json()["investigationId"]
    for q in ("UPDATE investigation_snapshots SET engine='x'", "DELETE FROM investigation_snapshots", "TRUNCATE investigation_snapshots", "DELETE FROM investigations WHERE id=%s", "DELETE FROM incidents WHERE id=%s"):
        with pytest.raises(psycopg.Error):
            a.sql(q, *([rid] if "investigations WHERE" in q else [iid] if "incidents WHERE" in q else []))
    assert a.get(f"/api/incidents/{iid}/runs/{rid}").json()["snapshot"]["checksumOk"]
    with psycopg.connect(a.url, autocommit=True) as c:  # the checksum and the size are rules of the table
        other = a.new()
        r2 = c.execute("INSERT INTO investigations (id,incident_id,org_id,mode,redactions,tokens_approx,latency_ms,steps,hypotheses) VALUES (gen_random_uuid(),%s,%s,'telemetry',0,0,0,'[]','[]') RETURNING id", (other, a.org)).fetchone()[0]
        for n, sha in ((3, "0" * 64), (2, "0" * 64)):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute("INSERT INTO investigation_snapshots (investigation_id,incident_id,org_id,engine,read_at,content,bytes,sha256) VALUES (%s,%s,%s,'x',now(),'{}',%s,%s)", (r2, other, a.org, n, sha))


def test_a_pasted_incident_uses_none_of_this(shop):
    a, _ = shop
    fill(a, 30)
    iid = incident(a)
    r = a.post("/api/investigate", json={"incidentId": iid})
    assert r.status_code == 200 and r.json()["mode"] != "telemetry"
    assert nothing_left(a, iid) == (0, 1, 0)
    x = a.get(f"/api/incidents/{iid}/runs/{r.json()['investigationId']}").json()
    assert x["snapshot"] is None and x["lateRecords"] is None and x["run"]["engine"] is None
