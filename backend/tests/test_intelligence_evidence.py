"""Saved evidence: it matches the originals, is saved completely or not at all, never changes, and stays inside one company. Real PostgreSQL."""
import hashlib
import json
import subprocess
import sys
import threading
import time

import psycopg
import pytest
from psycopg.rows import dict_row
from telemetry_data import log, metric, reported, run, span
from test_intelligence_limits import KB, SAVE, environment, nothing_left, sizes, store
from test_intelligence_limits import shop as limits  # noqa: F401
from test_intelligence_retrieval import HIDDEN, MIN, shop  # noqa: F401
from test_intelligence_scoring import SEC, SHOP, bad, decide, ok, world  # noqa: F401
from test_telemetry import connect, fresh, two  # noqa: F401
from test_tenancy import app, incident, join, person  # noqa: F401

from app import repo
from app.intelligence import citations, retrieval, settings, snapshots
from app.intelligence import run as runs


def rows(a, q, *p):
    with psycopg.connect(a.url, row_factory=dict_row) as c:
        return c.execute(q, p).fetchall()


def sha(ids):
    return hashlib.sha256(",".join(map(str, sorted(ids))).encode()).hexdigest()


@pytest.fixture()
def saved(world):  # noqa: F811
    """payment fails with logs and high memory, and is normal again later."""
    a = world
    a.traffic.requests(a.before, 40, SHOP).requests(a.start, 20, bad("gateway", bad("order", ok("inventory"), bad("payment")))).requests(a.start + 60 * SEC, 250, SHOP).write()
    a.add(*(log("payment", a.start + i * SEC, f"card service crashed, password=hunter2secret order {i}", "CRITICAL", trace_id=f"{50 + i:032x}") for i in range(10)))
    a.add(*(metric("payment", a.start + s * SEC, "process_memory_utilization_ratio", 0.97 if 0 <= s < 60 else 0.4) for s in range(-1500, 600, 15)))
    a.iid = reported(a, a.start, a.end)
    a.first = run(a, a.iid).json()
    a.shot = lambda rid=None: a.get(f"/api/incidents/{a.iid}/runs/{rid or a.first['investigationId']}").json()
    a.content = a.shot()["snapshot"]["content"]
    return a


# ---------- it matches the originals ----------

def test_every_original_is_the_stored_record(saved):
    a, seen = saved, 0
    for x in a.content["evidence"]:
        if x["id"][0] == "R":
            r, = rows(a, "SELECT *, encode(sha256(convert_to(raw::text, 'UTF8')), 'hex') AS sha FROM telemetry_records WHERE id=%s", x["recordId"])
            assert str(r["org_id"]) == a.content["companyId"] == a.org and str(r["connection_id"]) == x["connectionId"] and (r["kind"], r["service"], r["ts"].isoformat(), r["received_at"].isoformat(), r["sha"]) == (x["kind"], x["service"], x["time"].replace("Z", "+00:00"), x["receivedAt"], x["sha256"])
            assert (r["trace_id"], r["span_id"], r["parent_span_id"], r["value"], r["duration_ms"]) == tuple(x.get(k) for k in ("traceId", "spanId", "parentSpanId", "value", "durationMs"))
        else:
            ids = [r["id"] for r in rows(a, "SELECT id FROM telemetry_records WHERE org_id=%s AND trace_id=%s AND kind='span'", a.org, x["traceId"])]
            assert x["ref"]["records"] == len(ids) and x["ref"]["sha256"] == sha(ids)
        seen += 1
    assert seen > 20 and {x["id"][0] for x in a.content["evidence"]} == {"R", "T"} and "hunter2secret" not in json.dumps(a.content)


def test_every_calculated_value_can_be_checked_against_the_records(saved):
    a, c, window = saved, saved.content, {k: (v["start"], v["end"]) for k, v in saved.content["scope"]["windows"].items()}
    get = lambda where, w, *p: [r["id"] for r in rows(a, f"SELECT id FROM telemetry_records WHERE org_id=%s AND ts >= %s AND ts < %s AND {where}", a.org, *window[w], *p)]
    checked = 0
    for s in c["steps"]:
        ids = get("kind='span' AND service=%s AND attributes->>'span.kind'='server'", s["window"], s["of"])
        assert (s["total"], s["sha256"]) == (len(ids), sha(ids))
        checked += 1
    for m in c["readings"]:
        ids = get("kind='metric' AND service=%s AND name=%s", m["window"], m["service"], m["metric"])
        assert (m["readings"], m["ref"]["sha256"]) == (len(ids), sha(ids))
        checked += 1
    for x in c["logPatterns"]:
        ids = get("kind='log' AND service=%s AND severity IN ('ERROR','CRITICAL')", x["window"], x["service"])
        assert (x["count"], x["ref"]["sha256"]) == (len(ids), sha(ids))
        checked += 1
    for p in c["tracePatterns"]:
        ids = {r["trace_id"] for r in rows(a, "SELECT DISTINCT trace_id FROM telemetry_records WHERE org_id=%s AND ts >= %s AND ts < %s AND kind='span' AND attributes->>'http.status_code'='500'", a.org, *window["incident"])}
        assert (p["requests"], p["sha256"]) == (20, sha(ids)) and p["first"] == a.start.isoformat()
    assert checked > 10


def test_the_snapshot_says_who_what_when_and_with_which_rules(saved):
    a, c, s = saved, saved.content, saved.shot()["snapshot"]
    assert (c["companyId"], c["incidentId"], c["investigationId"], c["engine"]) == (a.org, a.iid, a.first["investigationId"], settings.ENGINE)
    assert c["settings"]["scoring"] == settings.SCORING and c["settings"]["timeline"] == settings.TIMELINE and c["scoringSha256"] == settings.SCORING_SHA
    assert c["settingsSha256"] == hashlib.sha256(json.dumps(c["settings"], sort_keys=True).encode()).hexdigest()
    text, = rows(a, "SELECT content, bytes, sha256 FROM investigation_snapshots WHERE investigation_id=%s", a.first["investigationId"])
    assert hashlib.sha256(text["content"].encode()).hexdigest() == text["sha256"] == s["sha256"] and len(text["content"].encode()) == text["bytes"] == s["bytes"] and s["checksumOk"]
    assert s["sha256"] in a.get(f"/api/audit/export?incidentId={a.iid}").text  # the complete checksum is also in the audit log, which cannot be changed either
    for p in c["points"]:
        assert p["points"] == pytest.approx(min(100, max(0, sum(p["parts"].values()))), abs=0.4)


def test_what_is_shown_is_what_was_saved_and_every_link_works(saved):
    c = saved.content
    assert saved.first["analysis"] == c["result"]["analysis"] and saved.first["evidenceItems"] == c["evidence"] and saved.first["hypotheses"] == c["result"]["hypotheses"] and saved.first["steps"] == c["result"]["steps"]
    assert citations.problems(c) == [] and len(citations.cited(c["result"])) > 30
    assert len({r["id"] for n in (*citations.FORMULAS, "evidence") for r in c[n]}) == sum(len(c[n]) for n in (*citations.FORMULAS, "evidence"))
    assert all(set(i[0] for i in citations.held(c)) <= set(c["formulas"]) for _ in (1,))
    broken = json.loads(json.dumps(c))
    broken["evidence"].pop(0)
    assert citations.problems(broken) == ["R1 is named but not saved"]


def test_the_evidence_outlives_the_telemetry(saved):
    a, before = saved, saved.shot()
    with psycopg.connect(a.url) as c:
        c.execute("DELETE FROM telemetry_records WHERE org_id=%s", (a.org,))
    after = a.shot()
    assert after["snapshot"] == before["snapshot"] and after["snapshot"]["checksumOk"]


def test_a_record_that_disappears_before_saving_is_marked(world, monkeypatch):  # noqa: F811
    a = world
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 20, bad("order", bad("payment"))).write()
    real = retrieval.originals

    def later(conn, scope, ids, traces):
        with psycopg.connect(a.url) as c:
            c.execute("DELETE FROM telemetry_records WHERE id=%s", (ids[0],))
        return real(conn, scope, ids, traces)

    monkeypatch.setattr(retrieval, "originals", later)
    iid = reported(a, a.start, a.end)
    r = run(a, iid).json()
    gone = [x for x in r["evidenceItems"] if x.get("deletedBeforeSaving")]
    assert len(gone) == 1 and set(gone[0]) == {"id", "recordId", "deletedBeforeSaving"}


# ---------- a part that went quiet, because the only service that used it is down ----------

@pytest.mark.parametrize("quiet_part,below", [("db:postgresql", ("db:postgresql", 5, False, [])), ("db:redis", ok("session", ("db:redis", 3, False, [])))])
@pytest.mark.parametrize("before", ["earlier", "lead"])
def test_a_part_that_only_a_stopped_service_used_is_not_known_and_cites_the_calls_before(world, quiet_part, below, before):  # noqa: F811
    a = world
    a.traffic.requests(a.before if before == "earlier" else a.start - 3 * MIN, 40, ok("order", ("call:payment", 5, False, [ok("payment", below)])))
    a.traffic.requests(a.start, 20, bad("order", ("call:payment", 5, True, [], {"exception__type": "ConnectError"}))).write()
    a.iid = reported(a, a.start, a.end)
    r = run(a, a.iid)
    assert r.status_code == 200, r.text
    x, = (s for s in r.json()["analysis"]["services"] if s["service"] == quiet_part)
    assert (x["status"], x["requests"]) == ("not known", 0)
    content = a.get(f"/api/incidents/{a.iid}/runs/{r.json()['investigationId']}").json()["snapshot"]["content"]
    items = {i["id"]: i for v in content.values() if isinstance(v, list) for i in v if isinstance(i, dict) and "id" in i}
    cited = [items[i] for i in x["evidence"]]
    assert cited and all(i["window"] == before and quiet_part in (i.get("of"), i.get("target"), i.get("service")) for i in cited)


def test_a_statement_without_any_evidence_is_still_refused(world, monkeypatch):  # noqa: F811
    a = world
    a.traffic.requests(a.before, 20, SHOP).requests(a.start, 20, SHOP).write()
    a.iid = reported(a, a.start, a.end)
    monkeypatch.setattr(citations.Book, "service", lambda self, o: [])
    assert run(a, a.iid).status_code == 500 and rows(a, "SELECT 1 FROM investigation_snapshots WHERE org_id=%s", a.org) == []


def test_never_more_than_150_originals(world):  # noqa: F811
    a = world
    for k in range(60):
        a.add(*(log(f"svc-{k}", a.start + i * SEC, f"broken {chr(65 + k % 26)}") for i in range(6)))
    r = run(a, reported(a, a.start, a.end)).json()
    assert len(r["evidenceItems"]) == 150 and r["snapshot"]["leftOut"]["evidence"] == 150 and all(any(i[0] == "R" for i in o["evidence"]) for o in r["analysis"]["observed"])


# ---------- all or nothing ----------

@pytest.mark.parametrize("module,name", [(repo, "save_investigation"), (retrieval, "originals"), (snapshots, "save"), (repo, "add_audit")])
@pytest.mark.parametrize("when", ["before", "after"])
def test_investigation_snapshot_and_audit_entry_are_one(saved, monkeypatch, module, name, when):
    a, real, count = saved, getattr(module, name), lambda: rows(saved, "SELECT (SELECT count(*) FROM investigations WHERE incident_id=%s) AS i, (SELECT count(*) FROM investigation_snapshots WHERE incident_id=%s) AS s, (SELECT count(*) FROM audit_log WHERE incident_id=%s AND action='investigation_run') AS a", *[saved.iid] * 3)[0]
    before = count()
    assert before == {"i": 1, "s": 1, "a": 1}

    def fail(*x, **k):
        if name == "add_audit" and x[3] != "investigation_run":
            return real(*x, **k)
        if when == "after":
            real(*x, **k)
        raise ValueError("lost")

    with monkeypatch.context() as m:
        m.setattr(module, name, fail)
        assert run(a, a.iid).status_code == 500 and count() == before
    assert run(a, a.iid).status_code == 200 and count() == {"i": 2, "s": 2, "a": 2}


def test_a_lost_connection_while_saving_leaves_nothing(saved, monkeypatch):
    a, real = saved, repo.add_audit

    def cut(conn, *x, **k):
        out = real(conn, *x, **k)
        if x[2] == "investigation_run":
            with psycopg.connect(a.url, autocommit=True) as c:
                c.execute("SELECT pg_terminate_backend(%s)", (conn.info.backend_pid,))
            time.sleep(0.2)
        return out

    monkeypatch.setattr(repo, "add_audit", cut)
    assert run(a, a.iid).status_code == 503
    assert rows(a, "SELECT (SELECT count(*) FROM investigations WHERE incident_id=%s) AS i, (SELECT count(*) FROM investigation_snapshots WHERE incident_id=%s) AS s", a.iid, a.iid) == [{"i": 1, "s": 1}]


# ---------- it never changes ----------

def test_the_database_refuses_every_way_to_change_or_remove_a_snapshot(saved):
    a, rid, before = saved, saved.first["investigationId"], saved.shot()["snapshot"]
    for q in ("UPDATE investigation_snapshots SET content='{}', bytes=2, sha256=encode(sha256('{}'), 'hex')", "UPDATE investigation_snapshots SET created_at=now()", "UPDATE investigation_snapshots SET org_id=gen_random_uuid()", "DELETE FROM investigation_snapshots", "TRUNCATE investigation_snapshots", "TRUNCATE investigations CASCADE",
              f"INSERT INTO investigation_snapshots SELECT * FROM investigation_snapshots WHERE investigation_id='{rid}' ON CONFLICT (investigation_id) DO UPDATE SET engine='x'",
              "MERGE INTO investigation_snapshots t USING (SELECT 1) s ON true WHEN MATCHED THEN DELETE", f"DELETE FROM investigations WHERE id='{rid}'", f"UPDATE investigations SET id=gen_random_uuid() WHERE id='{rid}'", f"DELETE FROM incidents WHERE id='{a.iid}'", f"DELETE FROM organizations WHERE id='{a.org}'"):
        with pytest.raises(psycopg.Error), psycopg.connect(a.url) as c:
            c.execute(q)
    assert a.shot()["snapshot"] == before


def test_repeated_runs_keep_earlier_runs_and_their_decisions(saved):
    a, one = saved, saved.first["investigationId"]
    before = a.shot()
    assert decide(a, a.iid, "confirm", hypothesisIndex=0, investigationId=one).json()["state"] == "confirmed"
    made = a.shot()["run"]["decisions"]
    assert [(d["action"], d["hypothesisIndex"]) for d in made] == [("confirm", 0)]
    a.traffic.requests(a.start + 300 * SEC, 30, bad("gateway", bad("order", bad("inventory")))).write()  # more telemetry arrives
    second = run(a, a.iid).json()
    third = run(a, a.iid).json()
    assert a.shot()["snapshot"] == before["snapshot"] and a.shot()["run"]["decisions"] == made and a.shot()["run"]["hypotheses"] == before["run"]["hypotheses"]
    assert second["analysis"] != a.first["analysis"] and a.shot(second["investigationId"])["run"]["decisions"] == []
    got = a.get(f"/api/incidents/{a.iid}/runs").json()["runs"]
    assert [r["id"] for r in got] == [third["investigationId"], second["investigationId"], one] and len({r["snapshotSha256"] for r in got}) == 3
    # a page that still shows the first run cannot decide about the newest one by mistake
    for action in ("confirm", "reject", "acknowledge", "correct"):
        r = decide(a, a.iid, action, hypothesisIndex=0, observedIndex=0, investigationId=one, correction={"service": "x", "cause": "y"})
        assert r.status_code == 409 and "newer investigation" in r.json()["error"], action
    assert decide(a, a.iid, "reject", hypothesisIndex=0, investigationId=third["investigationId"]).status_code == 200
    assert [d["action"] for d in a.shot(third["investigationId"])["run"]["decisions"]] == ["reject"] and a.shot()["run"]["decisions"] == made


# ---------- one company ----------

def test_no_item_and_no_number_of_another_company(world, shop):  # noqa: F811
    a, b = world, shop[1]
    a.traffic.requests(a.before, 30, ok("order", ok("payment"))).requests(a.start, 20, bad("order", bad("payment"))).write()
    prod = connect(a, "production")
    a.add(*(span(HIDDEN, a.start + i * SEC, 31 + i, 700 + i, 61, code=500) for i in range(20)), c=prod, environment="production")
    mine = b.add(*(span(HIDDEN, a.start + i * SEC, 31 + i, 800 + i, 61, code=500) for i in range(20)), *(log(HIDDEN, a.start + i * SEC, HIDDEN) for i in range(9)))  # the same trace ids
    iid = reported(a, a.start, a.end)
    r = run(a, iid)
    rid = r.json()["investigationId"]
    page = a.get(f"/api/incidents/{iid}/runs/{rid}")
    assert HIDDEN not in r.text and HIDDEN not in page.text and b.org not in page.text
    names = {x["recordId"] for x in r.json()["evidenceItems"] if "recordId" in x} | {i for x in r.json()["evidenceItems"] if "ref" in x for i in x["ref"]["examples"]}
    assert names and not names & set(mine)
    e = a.look()  # even when asked for them directly
    with psycopg.connect(a.url, row_factory=dict_row) as c:
        got = retrieval.originals(c, e.scope, mine, [f"{31:032x}"])
    assert got[0] == {} and set(got[1][f"{31:032x}"]["services"]) == {"order", "payment"}
    for url in (f"/api/incidents/{iid}/runs", f"/api/incidents/{iid}/runs/{rid}"):
        assert b.get(url).status_code == 404
    own = reported(b, a.start, a.end)
    assert b.get(f"/api/incidents/{own}/runs/{rid}").status_code == 404
    assert b.get("/api/telemetry/snapshots").json()["usedBytes"] == 0 < a.get("/api/telemetry/snapshots").json()["usedBytes"]
    assert decide(b, iid, "confirm", hypothesisIndex=0, investigationId=rid).status_code == 404


def test_the_database_refuses_a_snapshot_of_another_company(saved, shop):  # noqa: F811
    a, b = saved, shop[1]
    new = rows(a, "INSERT INTO investigations (id,incident_id,org_id,mode,redactions,tokens_approx,latency_ms,steps,hypotheses) VALUES (gen_random_uuid(),%s,%s,'telemetry',0,0,0,'[]','[]') RETURNING id", a.iid, a.org)
    with pytest.raises(psycopg.errors.ForeignKeyViolation), psycopg.connect(a.url) as c:
        c.execute("INSERT INTO investigation_snapshots (investigation_id,incident_id,org_id,engine,read_at,content,bytes,sha256) VALUES (%s,%s,%s,'x',now(),'{}',2,encode(sha256('{}'),'hex'))", (new[0]["id"], a.iid, b.org))


# ---------- a store that is almost full ----------

def everything(a):
    return a.sql("SELECT investigation_id::text, org_id::text, created_at, bytes, sha256, encode(sha256(convert_to(content,'UTF8')),'hex') FROM investigation_snapshots ORDER BY 1")


def test_two_companies_on_two_servers_and_one_common_place(limits):
    """Six saves of 600 bytes, three per company and process. The common limit has room for one more."""
    a, b = limits
    with psycopg.connect(a.url) as c:
        c.execute("DELETE FROM run_quota")
    store(a, [900])
    old = everything(a)
    make = lambda c: [f"{i}|{a.sql('INSERT INTO investigations (id,incident_id,org_id,mode,redactions,tokens_approx,latency_ms,steps,hypotheses) VALUES (gen_random_uuid(),%s,%s,%s,0,0,0,%s,%s) RETURNING id::text', i, c.org, 'telemetry', '[]', '[]')[0][0]}" for i in (a.new(c) for _ in range(3))]
    script = SAVE.replace("snapshots.company_limit = lambda: 1000", "snapshots.total_limit = lambda: 1600")
    pairs, at = (make(a), make(b)), time.time() + 3
    ps = [subprocess.Popen([sys.executable, "-c", script, c.org, ",".join(p), str(at)], env=environment(a.url), stdout=subprocess.PIPE, text=True) for c, p in zip((a, b), pairs)]
    got = " ".join(p.communicate(timeout=60)[0] for p in ps).split()
    assert sorted(got) == ["ok"] + ["snapshot_storage_full"] * 5
    now = everything(a)
    assert len(now) == 2 and sum(r[3] for r in now) == 1500 and [r for r in now if r in old] == old


def test_complete_runs_at_the_same_time_with_room_for_one(limits, monkeypatch):
    """Two companies investigate at once. Both pass the check before the run; only one snapshot fits when saving."""
    a, b = limits
    gate, real = threading.Barrier(2, timeout=8), snapshots.save
    ids = {c.org: a.new(c) for c in (a, b)}
    once = run(a, ids[a.org]).json()["snapshot"]["bytes"]
    old = everything(a)
    used = sum(r[3] for r in old)
    monkeypatch.setattr(runs, "_turn", threading.BoundedSemaphore(2))  # as on two servers
    monkeypatch.setattr(snapshots, "MAX_ONE", once + 500)
    sizes(monkeypatch, 10_000 * KB, used + once + 500)

    def together(*x, **k):
        gate.wait()
        return real(*x, **k)

    monkeypatch.setattr(snapshots, "save", together)
    out: dict = {}
    t = [threading.Thread(target=lambda c=c: out.__setitem__(c.org, run(c, ids[c.org]))) for c in (a, b)]
    [x.start() for x in t], [x.join(30) for x in t]
    assert sorted(r.status_code for r in out.values()) == [200, 409], [r.text[:200] for r in out.values()]
    lost = next(c for c in (a, b) if out[c.org].status_code == 409)
    assert out[lost.org].json()["code"] == "snapshot_storage_full" and str(used) not in out[lost.org].text
    now = everything(a)
    assert len(now) == len(old) + 1 and [r for r in now if r in old] == old and sum(r[3] for r in now) <= used + once + 500
    assert nothing_left(a, ids[lost.org])[0] == 0 and "investigation_refused" in lost.get(f"/api/audit/export?incidentId={ids[lost.org]}").text


def test_a_full_store_keeps_every_old_snapshot_and_reports_exact_numbers(limits, monkeypatch, caplog):
    a, b = limits
    store(a, [200 * KB] * 5)
    b.new, b.sql = lambda: a.new(b), a.sql
    store(b, [100 * KB])
    old = everything(a)
    report = lambda c: c.get("/api/telemetry/snapshots").json()
    exact = lambda c: a.sql("SELECT coalesce(sum(octet_length(content)),0)::bigint, count(*) FROM investigation_snapshots WHERE org_id=%s", c.org)[0]
    assert (report(a)["usedBytes"], report(a)["snapshots"]) == exact(a) and (report(b)["usedBytes"], report(b)["snapshots"]) == exact(b)
    sizes(monkeypatch, 1250 * KB, 100_000 * KB)
    x = report(a)
    assert (x["level"], x["usedPercent"], x["roomForRuns"]) == ("full", 80.0, 0) and run(a, a.new()).json()["code"] == "snapshot_storage_full"
    monkeypatch.setattr(snapshots, "MAX_ONE", 60 * KB)
    x = report(a)
    assert (x["level"], x["roomForRuns"]) == ("notice", 4) and "Room for at least 4 more" in x["message"]
    sizes(monkeypatch, 1251 * KB, 100_000 * KB)
    assert report(a)["level"] == "ok" and report(a)["message"] is None
    sizes(monkeypatch, 10_000 * KB, 1375 * KB)  # the common store: 1,100 KB used
    with caplog.at_level("WARNING", "aegis.snapshots"):
        assert run(b, a.new(b)).status_code == 200
    assert any("of the common storage is used" in r.message for r in caplog.records)
    assert [r for r in everything(a) if r in old] == old
