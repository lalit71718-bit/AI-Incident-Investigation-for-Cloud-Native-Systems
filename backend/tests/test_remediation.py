"""Stage 3: recommendation, approval, dry run, execution, recovery check and report. Real PostgreSQL and exact telemetry; the agent of the test shop is the
real one (lab/control.py) over HTTP, only Docker behind it is replaced."""
import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import psycopg
import pytest
from telemetry_data import log, metric, moment, put, reported, run, span
from test_telemetry import connect, fresh, two  # noqa: F401
from test_tenancy import app, incident, join, person  # noqa: F401

from app import db, remediation, remediation_routes, repo  # noqa: F401
from app.remediation import executor, recommend, verify, workflow
from app.remediation.registry import ACTIONS

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lab"))
import control  # noqa: E402

SEC, MIN = timedelta(seconds=1), timedelta(minutes=1)
TOKEN = "t" * 40
CALLS = ("api-gateway", "payment-service")


class Containers(control.Shop):
    """Docker is not used: this keeps the start times itself."""

    def __init__(self):
        super().__init__()
        self.started, self.restarts, self.answer, self.hold = dict.fromkeys(control.SERVICES, "2026-01-01T00:00:00Z"), [], None, 0

    def status(self):
        return [{"service": s, "state": "running", "startedAt": t} for s, t in self.started.items()]

    def restart(self, service):
        self.restarts.append(service)
        time.sleep(self.hold)
        if self.answer:
            return self.answer
        before, self.started[service] = self.started[service], datetime.now(timezone.utc).isoformat()
        return 200, {"operation": "restart", "service": service, "state": "running", "startedBefore": before, "startedAfter": self.started[service]}


@pytest.fixture()
def shop(two, fresh, test_db_url, monkeypatch):  # noqa: F811
    """Company A with a trouble that began 12 minutes ago and goes on: payment-service fails every second request. Its test shop is connected."""
    a, b = two
    a.conn, a.url = connect(a, "lab"), test_db_url
    a.containers = Containers()
    s = control.server(TOKEN, a.containers, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    for k, v in {"URL": f"http://127.0.0.1:{s.server_port}", "TOKEN": TOKEN, "ORG": a.org, "ENVIRONMENT": "lab"}.items():
        monkeypatch.setenv(f"AEGIS_DEMO_CONTROL_{k}", v)
    a.now, a.n = moment(0), 0
    a.start = a.now - 12 * MIN
    a.sql = lambda q, *p: _sql(test_db_url, q.replace("'ORG'", f"'{a.org}'"), p)
    traffic(a, a.start - 26 * MIN, a.start, every=6)
    traffic(a, a.start, a.now, every=4, fail=2)
    a.iid = reported(a, a.start, environment="lab")
    yield a, b
    s.shutdown()
    s.server_close()


def _sql(url, q, p):
    with psycopg.connect(url, autocommit=True) as c:
        r = c.execute(q, p)
        return r.fetchall() if r.description else None


def traffic(a, start, end, every=4.0, fail=0, slow=0, services=CALLS):
    """Requests api-gateway -> payment-service. Every `fail`-th one fails in payment-service, and so at its caller."""
    rows, at = [], start
    while at < end:
        a.n += 1
        bad, ms = bool(fail and a.n % fail == 0), 900.0 if slow and a.n % slow == 0 else 20.0
        code, status = (500, "error") if bad else (200, "unset")
        if "api-gateway" in services:
            rows.append(span("api-gateway", at, a.n, a.n * 10, ms=ms + 6, code=502 if bad else 200, status=status))
            rows.append(span("api-gateway", at + timedelta(milliseconds=2), a.n, a.n * 10 + 1, a.n * 10, ms + 3, "client", code, status, "POST", http__url="http://payment-service:8080/charge"))
        if "payment-service" in services:
            rows.append(span("payment-service", at + timedelta(milliseconds=3), a.n, a.n * 10 + 2, a.n * 10 + 1, ms, code=code, status=status, name="POST /charge"))
            if bad:
                rows.append(log("payment-service", at + timedelta(milliseconds=4), "request could not be completed", "CRITICAL", trace_id=f"{a.n:032x}"))
        at += every * SEC
    put(a.url, a.org, a.conn["id"], rows, environment="lab")


def base(a):
    return f"/api/incidents/{a.iid}/remediation"


def investigated(a, confirm=True):
    r = run(a, a.iid)
    assert r.status_code == 200, r.text
    if confirm:
        d = a.post("/api/decisions", json={"incidentId": a.iid, "action": "confirm", "hypothesisIndex": 0, "investigationId": r.json()["investigationId"]})
        assert d.status_code == 200, d.text
    return r.json()


def recommended(a, action="restart-service"):
    return next(x for x in a.get(base(a)).json()["recommendations"] if x["action"]["id"] == action)


def ask(a, action="restart-service", who=None):
    r = (who or a).post(base(a), json={"recommendationSha256": recommended(a, action)["sha256"]})
    assert r.status_code == 200, r.text
    return r.json()


def decide(who, a, q, decision="approve", reason="the evidence is clear", revision=None):
    return who.post(f"{base(a)}/{q['id']}/decision", json={"decision": decision, "reason": reason, "revision": revision or q["revision"]})


def dry(who, a, q):
    return who.post(f"{base(a)}/{q['id']}/dry-run")


def execute(who, a, q, confirm="payment-service", revision=None):
    return who.post(f"{base(a)}/{q['id']}/execute", json={"revision": revision or q["revision"], "confirm": confirm})


def ready(a):
    """Approved, and with a passed dry run after it."""
    investigated(a)
    q = decide(a, a, ask(a)).json()
    d = dry(a, a, q)
    assert d.status_code == 200 and d.json()["dryRuns"][-1]["state"] == "passed", d.text
    return d.json()


def log_of(a):
    return [(e["action"], e["detail"], e["actor"]) for e in a.get(f"/api/decisions?incidentId={a.iid}").json()["entries"]]


# ---------- recommendation ----------

def test_the_recommendation_comes_from_the_saved_evidence(shop):
    a, _ = shop
    done = investigated(a, confirm=False)
    o = a.get(base(a)).json()
    r = o["recommendations"][0]
    assert (r["action"]["id"], r["target"], r["environment"], r["cause"]["failure"]) == ("restart-service", "payment-service", "lab", "errors")
    assert o["blockedBy"] == "A person has to confirm the cause first." and r["executable"] and r["risk"]["level"] == "medium"
    assert {x["service"] for x in r["affected"]} == {"api-gateway"} and r["why"] and r["expected"] and r["sideEffects"] and "at most moderate" in r["strengthReason"]
    shot = a.get(f"/api/incidents/{a.iid}/runs/{done['investigationId']}").json()["snapshot"]["content"]
    ids = {i["id"] for v in shot.values() if isinstance(v, list) for i in v if isinstance(i, dict) and "id" in i}
    assert r["evidence"] and set(r["evidence"]) <= ids and all(set(x["evidence"]) <= ids for x in r["observed"] + r["affected"])
    assert a.get(base(a)).json()["recommendations"] == o["recommendations"] == recommend.build(shot)["recommendations"]  # always the same
    assert a.get(base(a)).json()["requests"] == []  # looking asks for nothing


def test_no_cause_no_recommendation_but_a_reason(shop):
    a, _ = shop
    a.iid = reported(a, a.start - 200 * MIN, a.start - 190 * MIN, environment="lab")
    run(a, a.iid)
    o = a.get(base(a)).json()
    assert o["recommendations"] == [] and "not sufficient" in o["insufficient"]["text"] and o["blockedBy"]
    assert a.post(base(a), json={"recommendationSha256": "0" * 64}).status_code == 409


def test_every_failure_has_a_rule_and_every_rule_a_listed_action():
    from app.intelligence.scoring import FAULT_KINDS

    assert set(recommend.RULES) == set(FAULT_KINDS)
    used = {x[0] for rules in [*recommend.RULES.values(), recommend.DATABASE] for x in rules}
    assert used == set(ACTIONS) and all(cap in recommend.STRENGTH and why for rules in recommend.RULES.values() for _, cap, why in rules)
    for a in ACTIONS.values():
        p = a.public()
        assert all(p[k] for k in ("id", "name", "description", "targetType", "preconditions", "requiredPermissions", "expectedImpact", "risk", "risks", "timeoutSeconds", "verification", "rollback")) and p["dryRun"]
        assert p["executable"] == (a.id in ("restart-service", "rollback-release")) and bool(p["whyNotExecutable"]) != p["executable"]


def snapshot_of(service="payment-service", failure="errors", confidence="high"):
    cause = {"service": service, "failure": failure, "title": "t", "confidence": confidence, "confidenceReasons": ["r"], "impact": [], "open": None, "evidence": ["C1"], "level": "hypothesis"}
    return {"scope": {"environment": "lab", "source": "synthetic", "preliminary": False}, "result": {"hypotheses": [{"service": service, "problem": 1}], "analysis": {"observed": [], "problems": [{"problem": 1, "causes": [cause], "candidates": [], "missing": []}], "missing": [], "answer": "suspected cause", "reason": "r"}}}


@pytest.mark.parametrize("service,failure,confidence,first,strength,executable,risk", [
    ("pay", "not reachable", "high", "restart-service", "strong", True, "medium"), ("pay", "memory", "medium", "restart-service", "moderate", True, "medium"), ("pay", "slow", "high", "restart-service", "weak", True, "medium"),
    ("pay", "errors", "low", "restart-service", "weak", False, "high"), ("db:postgresql", "errors", "low", "restore-database", "weak", False, "high"), ("db:postgresql", "not reachable", "high", "restore-database", "moderate", False, "high"), ("Pay; rm -rf /", "errors", "high", "restart-service", "moderate", False, "medium")])
def test_strength_and_risk(service, failure, confidence, first, strength, executable, risk):
    """Never surer than the cause, and nothing is executed on a weak suspicion or for a strange name."""
    r = recommend.build(snapshot_of(service, failure, confidence))["recommendations"][0]
    assert (r["action"]["id"], r["strength"], r["executable"], r["risk"]["level"]) == (first, strength, executable, risk) and bool(r["whyNotExecutable"]) != executable


# ---------- approval ----------

def test_approval_is_bound_to_what_was_seen(shop):
    a, _ = shop
    investigated(a, confirm=False)
    sha = recommended(a)["sha256"]
    r = a.post(base(a), json={"recommendationSha256": sha})
    assert r.status_code == 409 and "confirm the cause first" in r.json()["error"]
    investigated(a)
    assert a.post(base(a), json={"recommendationSha256": "0" * 64}).json()["code"] == "unknown_recommendation"
    q = ask(a)
    assert (q["state"], q["stateLabel"], q["requestedBy"], q["recommendation"]) == ("pending", "Pending approval", a.email, recommended(a))
    assert a.post(base(a), json={"recommendationSha256": sha}).json()["code"] in ("already_open", "unknown_recommendation")
    assert decide(a, a, q, reason=" ").status_code == 400 and decide(a, a, q, "maybe").status_code == 400 and decide(a, a, q, revision=7).json()["code"] == "changed"
    done = decide(a, a, q).json()
    assert (done["state"], done["decidedBy"], done["decisionReason"], done["selfApproved"]) == ("approved", a.email, "the evidence is clear", True) and done["approvalExpiresAt"]
    assert decide(a, a, q).json()["code"] == "changed" and decide(a, a, done).json()["code"] == "wrong_state" and decide(a, a, done, "reject").status_code == 409
    seen = log_of(a)
    assert any(x[0] == "remediation_approved" and q["id"] in x[1] and q["investigationId"] in x[1] and "the evidence is clear" in x[1] and x[2] == a.email for x in seen)
    assert [x[0] for x in seen].count("remediation_refused") >= 4  # refused steps are in the log too
    assert a.get(f"/api/decisions?incidentId={a.iid}").json()["state"] == "confirmed"  # the older state machine is untouched


def test_a_rejected_request_is_never_executed(shop):
    a, _ = shop
    investigated(a)
    q = decide(a, a, ask(a), "reject", "wrong moment").json()
    assert (q["state"], q["decisionReason"], q["approvalExpiresAt"]) == ("rejected", "wrong moment", None)
    assert execute(a, a, q).json()["code"] == "not_approved" and dry(a, a, q).status_code == 409 and a.containers.restarts == []
    assert ask(a)["id"] != q["id"]  # it can be asked for again


def test_roles(shop, app):  # noqa: F811
    a, _ = shop
    investigated(a)
    people = {r: join(app, a, r, r) for r in ("admin", "manager", "sre", "developer", "auditor")}
    assert people["auditor"].post(base(a), json={"recommendationSha256": recommended(a)["sha256"]}).status_code == 403
    q = ask(a, who=people["developer"])
    for r in ("developer", "auditor"):
        assert people[r].get(base(a)).status_code == 200
        assert [decide(people[r], a, q, d).status_code for d in ("approve", "reject")] == [403, 403]
        assert execute(people[r], a, q).status_code == 403
    refused = [(x[1], x[2]) for x in log_of(a) if x[0] == "remediation_refused" and x[2] == people["developer"].email]
    assert sum(x[0].startswith("decide refused") for x in refused) == 2 and sum(x[0].startswith("execute refused") for x in refused) == 1
    assert decide(people["auditor"], a, q, "cancel").status_code == 403 and dry(people["auditor"], a, q).status_code == 403
    done = decide(people["developer"], a, q, "cancel", "a mistake")  # people may take back their own request
    assert done.json()["state"] == "cancelled" and done.json()["cancelledBy"] == people["developer"].email
    for r in ("admin", "manager", "sre"):
        q = decide(people[r], a, ask(a, who=people["developer"])).json()
        assert q["state"] == "approved" and not q["selfApproved"]
        assert decide(people["developer"], a, q, "cancel").status_code == 200
    assert a.containers.restarts == []


def test_a_new_investigation_or_a_withdrawn_diagnosis_ends_the_approval(shop):
    a, _ = shop
    q = ready(a)
    assert a.post("/api/decisions", json={"incidentId": a.iid, "action": "reject"}).status_code == 200
    assert execute(a, a, q).json()["code"] == "not_confirmed"
    investigated(a)
    assert execute(a, a, q).json()["code"] == "outdated" and a.containers.restarts == []
    new = ask(a)  # replaces the old one
    assert new["id"] != q["id"] and [x["state"] for x in a.get(base(a)).json()["requests"]] == ["pending", "cancelled"]


def test_the_approver_must_still_be_allowed(shop, app):  # noqa: F811
    a, _ = shop
    sre = join(app, a, "sam", "sre")
    investigated(a)
    q = decide(sre, a, ask(a)).json()
    q = dry(a, a, q).json()
    assert a.patch(f"/api/orgs/members/{sre.uid}", json={"role": "developer"}).status_code == 200
    r = execute(a, a, q)
    assert r.status_code == 409 and "may not approve" in r.json()["error"] and a.containers.restarts == []


# ---------- dry run ----------

def test_a_dry_run_changes_nothing(shop):
    a, _ = shop
    investigated(a)
    q = dry(a, a, ask(a)).json()
    d = q["dryRuns"][0]
    assert d["simulation"] and d["result"]["simulation"] and d["result"]["changed"] == "nothing" and d["state"] == "passed" and d["result"]["expected"] and d["result"]["risks"] and "api-gateway" in d["result"]["verification"]
    assert [c["id"] for c in d["result"]["conditions"]] == ["cause", "allowlist", "target", "trouble", "alone"] and all(c["ok"] for c in d["result"]["conditions"])
    assert "requests failed" in next(c for c in d["result"]["conditions"] if c["id"] == "trouble")["detail"].replace("stored requests", "requests")
    assert a.containers.restarts == [] and q["state"] == "pending" and q["execution"] is None
    assert any(x[0] == "remediation_dry_run" and "simulation, nothing was changed" in x[1] for x in log_of(a))


def test_a_dry_run_never_calls_the_operation(shop, monkeypatch):
    a, _ = shop
    monkeypatch.setattr(executor.Shop, "run", lambda *x, **k: pytest.fail("a dry run must not execute"))
    investigated(a)
    assert dry(a, a, ask(a)).status_code == 200


def test_an_action_without_a_safe_way_is_only_simulated(shop):
    a, _ = shop
    investigated(a)
    q = decide(a, a, ask(a, "rollback-release")).json()
    d = dry(a, a, q).json()
    r = d["dryRuns"][0]
    assert r["state"] == "blocked" and "AEGIS would do nothing" in r["result"]["would"]
    assert execute(a, a, d).json()["code"] == "dry_run_first" and a.containers.restarts == []
    a.sql("ALTER TABLE remediation_runs DISABLE TRIGGER USER; UPDATE remediation_runs SET state='passed' WHERE request_id='%s'; ALTER TABLE remediation_runs ENABLE TRIGGER USER" % q["id"])
    assert execute(a, a, d).json()["code"] == "conditions" and a.containers.restarts == []  # even with a forged dry run


def test_trouble_that_is_over_or_unknown_blocks(shop):
    a, _ = shop
    investigated(a)
    q = ask(a)
    a.sql("DELETE FROM telemetry_records WHERE org_id=%s AND ts > %s", a.org, a.now - 6 * MIN)
    c = lambda: next(c for c in dry(a, a, q).json()["dryRuns"][-1]["result"]["conditions"] if c["id"] == "trouble")
    assert not c()["ok"] and "no telemetry" in c()["detail"]
    traffic(a, a.now - 6 * MIN, a.now, 4)
    assert not c()["ok"] and "look normal" in c()["detail"]


# ---------- execution ----------

def test_the_execution_and_its_record(shop):
    a, _ = shop
    q = ready(a)
    r = execute(a, a, q)
    assert r.status_code == 200, r.text
    x = r.json()
    e = x["execution"]
    assert (x["state"], e["state"], e["operator"], e["simulation"]) == ("completed", "succeeded", a.email, False) and e["result"]["answer"]["startedAfter"] != e["result"]["answer"]["startedBefore"]
    assert a.containers.restarts == ["payment-service"] and x["verifications"] == []
    words = [w for w in log_of(a) if w[0] in ("remediation_started", "remediation_finished")]
    assert len(words) == 2 and "This is not a recovery" in words[1][1] and TOKEN not in json.dumps(x) + json.dumps(words)
    h = a.get("/api/orgs/remediation-history").json()["runs"]
    assert [(i["kind"], i["simulation"], i["state"], i["target"], i["approvedBy"], i["verification"]) for i in h] == [("execution", False, "succeeded", "payment-service", a.email, None), ("dry-run", True, "passed", "payment-service", a.email, None)]
    again = execute(a, a, x)
    assert again.json()["code"] == "not_approved" and a.containers.restarts == ["payment-service"]
    assert a.get(f"{base(a)}/{q['id']}/report").json()["finalStatus"]["status"] == "not checked"  # an execution alone is never a recovery


def test_no_execution_without_each_of_the_steps(shop):
    a, _ = shop
    investigated(a)
    q = ask(a)
    assert execute(a, a, q).json()["code"] == "not_approved"
    dry(a, a, q)  # before the approval: does not count
    q = decide(a, a, q).json()
    assert execute(a, a, q).json()["code"] == "dry_run_first"
    dry(a, a, q)
    assert execute(a, a, q, confirm="order-service").json()["code"] == "confirm" and execute(a, a, q, confirm="").status_code == 400
    a.sql("ALTER TABLE remediation_requests DISABLE TRIGGER USER; UPDATE remediation_requests SET approval_expires_at=now() - interval '1 second', decided_at=now() - interval '1 hour', requested_at=now() - interval '2 hours' WHERE id='%s'; ALTER TABLE remediation_requests ENABLE TRIGGER USER" % q["id"])
    assert execute(a, a, q).json()["code"] == "approval_ended" and a.containers.restarts == []
    assert a.get(base(a)).json()["requests"][0]["approvalExpired"]


def test_two_people_at_once_restart_only_once(shop):
    a, _ = shop
    q = ready(a)
    a.containers.hold = 0.5
    out = []
    ts = [threading.Thread(target=lambda: out.append(execute(a, a, q).status_code)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(out) == [200, 409, 409, 409] and a.containers.restarts == ["payment-service"]


def test_one_change_at_a_time(shop):
    """After an execution the next one waits until the first has been watched to its end, also for another incident."""
    a, _ = shop
    assert execute(a, a, ready(a)).status_code == 200
    a.iid = reported(a, a.start, environment="lab")
    investigated(a)
    c = next(c for c in dry(a, a, ask(a)).json()["dryRuns"][0]["result"]["conditions"] if c["id"] == "alone")
    assert not c["ok"] and "still being watched" in c["detail"]


def test_the_last_change_is_looked_at_again_under_the_lock(shop, monkeypatch):
    """Two people, two incidents, the same moment: both saw good conditions, and one was faster."""
    a, _ = shop
    first, q1 = a.iid, ready(a)
    a.iid = reported(a, a.start, environment="lab")
    q2, second = ready(a), a.iid
    real = workflow._conditions

    def slow(ctx, incident, r):
        out = real(ctx, incident, r)
        if incident["id"] == second:
            a.iid = first
            assert execute(a, a, q1).status_code == 200
            a.iid = second
        return out

    monkeypatch.setattr(workflow, "_conditions", slow)
    r = execute(a, a, q2)
    assert r.status_code == 409 and "still being watched" in r.json()["error"] and a.containers.restarts == ["payment-service"]


@pytest.mark.parametrize("answer,state,checked", [((500, {"error": "Docker did not restart the service.", "attempted": True}), "failed", True), ((409, {"error": "payment-service does not run in the test shop.", "attempted": False}), "failed", False),
                                                  ((200, {"operation": "restart", "service": "order-service", "state": "running", "startedBefore": "a", "startedAfter": "b"}), "failed", True), ((200, {"service": "payment-service", "state": "running", "startedBefore": "a", "startedAfter": "a"}), "failed", True), ((200, ["?"]), "unknown", True)])
def test_a_failed_execution_is_failed(shop, answer, state, checked):
    a, _ = shop
    q = ready(a)
    a.containers.answer = answer
    x = execute(a, a, q).json()
    assert (x["state"], x["execution"]["state"], x["execution"]["canBeChecked"]) == ("failed", state, checked) and x["execution"]["error"]
    r = a.post(f"{base(a)}/{q['id']}/recovery")
    assert r.status_code == (425 if checked else 409)


def test_a_timeout_is_not_a_success(shop, monkeypatch):
    a, _ = shop
    q = ready(a)
    a.containers.hold = 2
    real = executor.Shop.run
    monkeypatch.setattr(executor.Shop, "run", lambda self, o, s, r, seconds, commit=None: real(self, o, s, r, 0.3, commit))
    x = execute(a, a, q).json()
    assert (x["state"], x["execution"]["state"]) == ("failed", "timed-out") and "may have happened" in x["execution"]["error"]


def test_a_server_that_died_leaves_an_unknown_result(shop, monkeypatch):
    a, _ = shop
    q = ready(a)

    def dies(*_, **__):
        raise RuntimeError("the server is gone")

    with monkeypatch.context() as m, pytest.raises(RuntimeError, match="server is gone"):
        m.setattr(workflow, "_finish", dies)
        execute(a, a, q)
    assert a.get(base(a)).json()["requests"][0]["state"] == "executing"
    a.sql("ALTER TABLE remediation_runs DISABLE TRIGGER USER; UPDATE remediation_runs SET started_at=now() - interval '5 minutes', deadline_at=now() - interval '4 minutes' WHERE kind='execution' AND org_id='ORG'; ALTER TABLE remediation_runs ENABLE TRIGGER USER")
    x = a.get(base(a)).json()["requests"][0]
    assert (x["state"], x["execution"]["state"]) == ("failed", "unknown") and any(w[0] == "remediation_finished" and w[2] == "AEGIS" for w in log_of(a))


def lost(a, q, monkeypatch, ago="4 minutes"):
    """An execution whose server stopped before it recorded the end, `ago` after the deadline."""
    def dies(*_, **__):
        raise RuntimeError("the server is gone")

    with monkeypatch.context() as m, pytest.raises(RuntimeError, match="server is gone"):
        m.setattr(workflow, "_finish", dies)
        execute(a, a, q)
    late(a, ago)


def late(a, ago):
    a.sql(f"ALTER TABLE remediation_runs DISABLE TRIGGER USER; UPDATE remediation_runs SET started_at=now() - interval '{ago}' - interval '60 seconds', deadline_at=now() - interval '{ago}' WHERE state='running' AND org_id='ORG'; ALTER TABLE remediation_runs ENABLE TRIGGER USER")


def runs_of(a):
    """Straight from the database: nothing here opens a page or calls AEGIS."""
    return a.sql("SELECT r.state, r.ended_at = r.deadline_at, q.state, r.ended_at FROM remediation_runs r JOIN remediation_requests q ON q.id=r.request_id WHERE r.kind='execution' AND r.org_id='ORG' ORDER BY r.started_at")


def until(what, seconds=30):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.1)


def test_a_killed_server_blocks_nothing_after_the_next_start(shop, tmp_path):
    """A real server process is killed in the middle of an execution and started again. Nobody opens a page."""
    a, _ = shop
    q = ready(a)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    procs = []

    def server():
        env = {**os.environ, "DATABASE_URL": a.url, "AEGIS_REQUIRE_AUTH": "1", "GEMINI_API_KEY": "", "AEGIS_DATA_DIR": str(tmp_path)}
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"], cwd=Path(__file__).resolve().parents[1], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        return procs[-1]

    def up():
        try:
            return httpx.get(f"http://127.0.0.1:{port}/api/health", trust_env=False, timeout=2).status_code < 500
        except httpx.HTTPError:
            return False

    try:
        first = server()
        until(up)
        a.containers.hold = 4
        body = {"revision": q["revision"], "confirm": "payment-service"}
        cookies = "; ".join(f"{c.name}={c.value}" for c in a.cookies.jar)
        asked = threading.Thread(target=lambda: pytest.raises(httpx.HTTPError, httpx.post, f"http://127.0.0.1:{port}{base(a)}/{q['id']}/execute", json=body, headers={"cookie": cookies, "x-aegis-org": a.org}, trust_env=False, timeout=30))
        asked.start()
        until(lambda: a.containers.restarts)
        first.kill()
        first.wait()
        asked.join()
        assert [r[:3] for r in runs_of(a)] == [("running", None, "executing")]
        late(a, "2 minutes")
        server()
        until(lambda: runs_of(a)[0][0] != "running")
        assert [r[:3] for r in runs_of(a)] == [("unknown", True, "failed")] and a.containers.restarts == ["payment-service"]  # not a success, and not done twice
    finally:
        for p in procs:
            p.kill()
            p.wait()


def test_a_lost_execution_ends_without_a_visitor(shop, monkeypatch):
    """Another server that is still alive does it as well, and goes on after an error."""
    a, _ = shop
    lost(a, ready(a), monkeypatch)
    monkeypatch.setattr(remediation_routes, "SETTLE_S", 0.05)
    real, calls = workflow.settle, []

    def shaky(*x):
        calls.append(1)
        if len(calls) == 1:
            raise psycopg.OperationalError("the database is away")
        return real(*x)

    monkeypatch.setattr(workflow, "settle", shaky)

    async def alive():
        t = asyncio.create_task(remediation_routes.settle_forever())
        for _ in range(200):
            await asyncio.sleep(0.05)
            if len(calls) > 2:
                break
        t.cancel()

    asyncio.run(alive())
    assert runs_of(a)[0][:3] == ("unknown", True, "failed")
    assert [x[2] for x in log_of(a) if x[0] == "remediation_finished"] == ["AEGIS"]


def test_a_server_that_cannot_execute_looks_rarely(shop, monkeypatch):
    waits = []

    async def nap(s):
        waits.append(s)
        raise asyncio.CancelledError

    for env, running, want in (({}, False, remediation_routes.SETTLE_S), ({"AEGIS_DEMO_CONTROL_URL": ""}, False, remediation_routes.REST_S), ({"AEGIS_DEMO_CONTROL_URL": ""}, True, remediation_routes.SETTLE_S), ({"AEGIS_PUBLIC": "1"}, False, remediation_routes.REST_S)):
        with monkeypatch.context() as m:
            for k, v in env.items():
                m.setenv(k, v)
            m.setattr(workflow, "settle", lambda *_, r=running: r)
            m.setattr(remediation_routes.asyncio, "sleep", nap)
            with pytest.raises(asyncio.CancelledError):
                asyncio.run(remediation_routes.settle_forever())
        assert waits.pop() == want


def test_only_lost_executions_are_ended_and_only_once(shop, monkeypatch):
    a, b = shop
    lost(a, ready(a), monkeypatch, ago="20 seconds")  # inside the grace period: the server may still be alive
    assert workflow.settle() is True and runs_of(a)[0][0] == "running"
    late(a, "31 seconds")
    workflow.settle(b.org)  # one company does not touch the executions of another
    assert runs_of(a)[0][0] == "running"
    ts = [threading.Thread(target=workflow.settle) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    done = [x for x in log_of(a) if x[0] == "remediation_finished"]
    assert runs_of(a)[0][0] == "unknown" and len(done) == 1 and "counts as the end" in done[0][1] and workflow.settle() is False
    assert a.sql("SELECT count(*) FROM audit_log WHERE org_id=%s AND action LIKE 'remediation_%%'", b.org)[0][0] == 0


def test_the_next_change_does_not_wait_for_a_page(shop, monkeypatch):
    """The environment is free when the time of the lost execution is over, counted from its deadline and not from the moment when somebody noticed."""
    a, _ = shop
    q = ready(a)
    lost(a, q, monkeypatch, ago="6 minutes")
    new = a.post(base(a), json={"recommendationSha256": q["recommendation"]["sha256"]})  # the first call after the crash
    assert new.status_code == 200, new.text
    q = decide(a, a, new.json()).json()
    d = dry(a, a, q).json()["dryRuns"][-1]
    assert d["state"] == "passed", d["result"]["conditions"]
    assert execute(a, a, q).json()["execution"]["state"] == "succeeded"


def test_a_lost_execution_is_still_watched_and_checked(shop, monkeypatch):
    a, _ = shop
    q = ready(a)
    lost(a, q, monkeypatch, ago="90 seconds")
    workflow.settle()
    x = a.get(base(a)).json()["requests"][0]["execution"]
    assert x["state"] == "unknown" and x["canBeChecked"] and x["endedAt"] == x["deadlineAt"]
    with db.read() as conn:
        assert "still being watched" in workflow._busy(conn, a.org, "lab")
    r = a.post(f"{base(a)}/{q['id']}/recovery")
    assert r.status_code == 425 and int(r.headers["retry-after"]) < 260  # 15 + 300 + 20 seconds after the deadline, 90 of them are over


# ---------- where execution is possible at all ----------

@pytest.mark.parametrize("name,value,word", [("AEGIS_DEMO_CONTROL_ORG", "00000000-0000-0000-0000-00000000000f", "No isolated test shop"), ("AEGIS_DEMO_CONTROL_ENVIRONMENT", "production", "No isolated test shop"), ("AEGIS_DEMO_CONTROL_URL", "", "No isolated test shop"), ("AEGIS_DEMO_CONTROL_URL", "http://example.com:80", "not set up correctly"),
                                             ("AEGIS_DEMO_CONTROL_URL", "http://127.0.0.1@example.com:80", "not set up correctly"), ("AEGIS_DEMO_CONTROL_URL", "https://127.0.0.1:8098/x", "not set up correctly"), ("AEGIS_DEMO_CONTROL_TOKEN", "short", "not set up correctly"), ("AEGIS_PUBLIC", "1", "public")])
def test_only_the_named_company_and_environment_can_execute(shop, monkeypatch, name, value, word):
    a, _ = shop
    monkeypatch.setenv(name, value)
    got, reason = executor.connected(a.org, "lab", "synthetic")
    assert got is None and word in reason


def test_a_server_without_a_shop_only_simulates(shop, monkeypatch):
    a, _ = shop
    q = ready(a)
    monkeypatch.delenv("AEGIS_DEMO_CONTROL_URL")
    r = execute(a, a, q)
    assert r.status_code == 409 and "No isolated test shop" in r.json()["error"] and a.containers.restarts == []
    assert not a.get(base(a)).json()["executor"]["connected"] and executor.connected(a.org, "lab", "live")[0] is None


# ---------- companies ----------

def test_another_company_sees_and_changes_nothing(shop):
    a, b = shop
    q = ready(a)
    mine = reported(b, b_start := a.start, environment="lab")
    assert b_start
    for path in (base(a), f"{base(a)}/{q['id']}/report", f"/api/incidents/{mine}/remediation/{q['id']}/report"):
        assert b.get(path).status_code == 404
    calls = [("", {"recommendationSha256": "x"}), (f"/{q['id']}/decision", {"decision": "cancel", "reason": "hello", "revision": q["revision"]}), (f"/{q['id']}/dry-run", {}), (f"/{q['id']}/execute", {"revision": q["revision"], "confirm": "payment-service"}), (f"/{q['id']}/recovery", {})]
    for path, body in calls:
        assert b.post(base(a) + path, json=body).status_code == 404, path
        if path:
            assert b.post(f"/api/incidents/{mine}/remediation{path}", json=body).status_code == 404, path  # a foreign request under an incident of one's own
    assert b.get("/api/orgs/remediation-history").json()["runs"] == [] and q["id"] not in b.get(f"/api/incidents/{mine}/remediation").text
    assert a.get(base(a)).json()["requests"][0]["state"] == "approved" and a.containers.restarts == []


# ---------- recovery ----------

def executed(a, minutes=7):
    """As if the execution had been `minutes` ago, so that the window after it is over. The trouble goes on until then.

    Its time is counted from the test data (a.now), not from the clock. A request fails every 8 seconds, so the 5 minutes before the execution hold
    37 or 38 failed ones, depending on where they begin: with the clock, the seconds that the steps above take decided it. Two seconds later than
    the data puts the edges of the window between two requests, and it always holds 38 of 75."""
    q = ready(a)
    assert execute(a, a, q).status_code == 200
    a.at = a.now + 2 * SEC - minutes * MIN
    a.sql("ALTER TABLE remediation_runs DISABLE TRIGGER USER; UPDATE remediation_runs SET started_at=%(t)s, ended_at=%(t)s::timestamptz + interval '4 seconds', deadline_at=%(t)s::timestamptz + interval '60 seconds' WHERE kind='execution' AND org_id='ORG'; ALTER TABLE remediation_runs ENABLE TRIGGER USER".replace("%(t)s", f"'{a.at.isoformat()}'"))
    a.sql("DELETE FROM telemetry_records WHERE org_id=%s AND ts >= %s", a.org, a.at)
    return q


def checked(a, q):
    r = a.post(f"{base(a)}/{q['id']}/recovery")
    assert r.status_code == 200, r.text
    return r.json()["verifications"][-1]


def test_recovered(shop):
    a, _ = shop
    put(a.url, a.org, a.conn["id"], [log("payment-service", a.start - 20 * MIN, "payment-service started", "INFO")], environment="lab")  # one line in normal times
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4)
    v = checked(a, q)
    c = v["content"]
    assert v["verdict"] == "recovered" and v["checksumOk"], c["reason"]
    assert {(s["service"], s["signal"], s["state"]) for s in c["signals"]} >= {("payment-service", "errors", "gone"), ("api-gateway", "errors", "gone"), ("payment-service", "logs", "gone")}
    m = next(m for m in c["measured"] if m["service"] == "payment-service")
    assert m["before"]["failedShare"] == pytest.approx(0.5, abs=0.03) and m["after"]["failed"] == 0 and m["after"]["requests"] == 75 and m["usual"]["failed"] == 0
    assert c["windows"]["after"]["start"] == (a.at + 19 * SEC).isoformat() and c["windows"]["after"]["end"] == (a.at + 319 * SEC).isoformat()
    ids = {e["record"] for e in c["evidence"]}
    real = {r[0] for r in a.sql("SELECT id FROM telemetry_records WHERE org_id=%s", a.org)}
    assert ids and ids <= real and all(e["window"] == "before" and e["text"] for e in c["evidence"])


def test_logs_that_stopped_arriving_are_not_a_recovery(shop):
    """The service wrote log lines in normal times. After the action none arrive, so nobody can say whether there are errors in them."""
    a, _ = shop
    put(a.url, a.org, a.conn["id"], [log("payment-service", a.start - 25 * MIN + i * 30 * SEC, "charge done", "INFO") for i in range(50)], environment="lab")
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4)
    v = checked(a, q)
    assert v["verdict"] == "insufficient evidence" and "payment-service (error lines)" in v["content"]["reason"]


def test_not_recovered(shop):
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, fail=2)
    v = checked(a, q)
    assert v["verdict"] == "not recovered" and all(s["state"] == "still there" for s in v["content"]["signals"])
    assert any(e["window"] == "after" for e in v["content"]["evidence"])
    r = a.get(f"{base(a)}/{q['id']}/report").json()
    assert r["finalStatus"]["status"] == "not recovered" and r["execution"]["state"] == "succeeded"
    m = a.get(f"{base(a)}/{q['id']}/report?format=md").text
    assert "(before, " in m and "(after, " in m


def test_partially_recovered(shop):
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, fail=8)  # from 50% to 12%
    v = checked(a, q)
    assert v["verdict"] == "partially recovered" and "improved" in {s["state"] for s in v["content"]["signals"]}


# A result may not be better than the telemetry. Before the action 38 of 75 requests failed in every one of these cases.

def test_few_requests_that_all_fail_are_no_improvement(shop):
    """The case that was once called "Better, but not over": 8 requests after the action, and all of them failed."""
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 20 * SEC, a.at + 319 * SEC, 40, fail=1)
    v = checked(a, q)
    assert v["verdict"] == "insufficient evidence" and "Better" not in v["content"]["reason"]
    assert "Still abnormal: payment-service (error lines)" in v["content"]["reason"] and "payment-service: 8 of 8 requests failed after the action, 38 of 75 before" in v["content"]["reason"]


def test_fast_failures_are_no_improvement(shop):
    """Slow, and half of the requests fail. Afterwards all fail, and quickly: the response time is normal again, but the service got worse."""
    a, _ = shop
    traffic(a, a.start, a.now, every=8, slow=1)
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, fail=1)
    v = checked(a, q)
    assert ("payment-service", "latency", "gone") in {(s["service"], s["signal"], s["state"]) for s in v["content"]["signals"]}
    assert v["verdict"] == "not recovered" and "payment-service: 38 of 112 (33.9%) before the action, 75 of 75 (100%) after" in v["content"]["reason"]


def test_a_worse_target_is_no_partial_recovery(shop):
    """The caller gets along without the target, which now fails every time."""
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, fail=1, services=("payment-service",))
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, services=("api-gateway",))
    v = checked(a, q)
    assert v["verdict"] == "not recovered" and ("api-gateway", "errors", "gone") in {(s["service"], s["signal"], s["state"]) for s in v["content"]["signals"]}


def _numbers(before, after):
    f = lambda failed, total: {"requests": total, "failed": failed, "failedShare": failed / total if total else None, "p95Ms": 20.0, "errorLines": 0}
    return {"usual": f(0, 200), "before": f(*before), "after": f(*after)}


HALF, NONE, ALL, GOOD, LESS = (38, 75), (0, 75), (75, 75), (0, 75), (9, 75)


@pytest.mark.parametrize("rows,new,quiet,before,after,verdict", [
    ("errors:gone", "", "", HALF, GOOD, "recovered"),
    ("errors:gone logs:gone", "", "", HALF, GOOD, "recovered"),
    ("errors:improved", "", "", HALF, LESS, "partially recovered"),
    ("errors:gone latency:still there", "", "", HALF, GOOD, "partially recovered"),
    ("errors:gone logs:still there", "", "", HALF, GOOD, "partially recovered"),
    ("errors:gone", "latency", "", HALF, GOOD, "partially recovered"),
    ("errors:improved logs:not measured", "", "", HALF, LESS, "partially recovered"),
    ("errors:still there", "", "", HALF, HALF, "not recovered"),
    ("errors:still there latency:gone", "", "", HALF, HALF, "not recovered"),            # as many failures, only faster
    ("errors:still there health:gone", "", "", HALF, ALL, "not recovered"),              # it answers again, with failures
    ("latency:gone", "errors", "", NONE, ALL, "not recovered"),                          # slow before, failing now
    ("health:gone", "errors", "", (0, 0), ALL, "not recovered"),
    ("health:gone", "", "", NONE, (8, 8), "insufficient evidence"),                      # too few requests to judge, but they fail
    ("health:gone errors:not measured logs:still there", "", "", HALF, (8, 8), "insufficient evidence"),
    ("errors:not measured logs:still there", "", "", HALF, (8, 8), "insufficient evidence"),
    ("errors:not measured", "latency", "", HALF, (0, 0), "insufficient evidence"),
    ("errors:gone", "", "pay", HALF, GOOD, "insufficient evidence"),
    ("errors:gone logs:still there", "", "pay", HALF, GOOD, "insufficient evidence"),     # it went silent halfway
    ("", "", "", NONE, GOOD, "insufficient evidence"),
])
def test_the_result_is_never_better_than_the_telemetry(rows, new, quiet, before, after, verdict):
    row = lambda signal, state: {"service": "pay", "signal": signal, "label": verify.WORDS[signal], "state": state, "text": f"abnormal {signal}"}
    got, reason = verify._verdict([row(*r.split(":")) for r in re.split(r" (?=\w+:)", rows) if r], [row(n, "new") for n in new.split()], [{"service": s} for s in quiet.split()], ["pay"], {"pay": _numbers(before, after)})
    assert got == verdict, reason
    assert ("Better" in reason or "is over" in reason) <= (verdict == "partially recovered") and ("normal again" in reason) == (verdict == "recovered")


@pytest.mark.parametrize("before,after,words", [
    ((240, 400), (240, 399), "240 of 400 (60%) before the action, 240 of 399 (60.2%) after"),  # the figures of the live run of 28 December 2026
    ((240, 399), (240, 400), "240 of 399 (60.2%) before the action, 240 of 400 (60%) after"),
    ((240, 400), (240, 400), "240 of 400 (60%) before the action, 240 of 400 (60%) after"),
    ((40, 400), (400, 400), "40 of 400 (10%) before the action, 400 of 400 (100%) after"),
    ((0, 0), (12, 12), "0 of 0 before the action, 12 of 12 (100%) after"),
])
def test_not_recovered_gives_figures_and_claims_no_increase(before, after, words):
    """The result is the same as before the correction of the words; only the sentence is another one."""
    n = {k: {"failed": f, "requests": r, "failedShare": f / r if r else None} for k, (f, r) in (("before", before), ("after", after))}
    verdict, reason = verify._verdict([{"service": "order-service", "signal": "errors", "label": "failed requests", "state": "still there"}], [], [], ["order-service"], {"order-service": n})
    assert verdict == "not recovered" and reason == f"The trouble is still there: order-service (failed requests). Failed requests: order-service: {words}."
    assert not re.search(r"larger|more|worse|rose|increas|higher", reason)


def test_a_report_of_an_older_check_repeats_no_unproven_increase(shop, monkeypatch):
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, fail=2)
    real, claim = verify._verdict, "order-service: 240 of 399 requests failed after the action, 240 of 400 before."
    with monkeypatch.context() as old:
        old.setattr(verify, "_verdict", lambda *x: (real(*x)[0], f"The trouble is still there. A larger share of requests fails than before: {claim}"))
        v = checked(a, q)
    r, m = (a.get(f"{base(a)}/{q['id']}/report{f}") for f in ("", "?format=md"))
    assert r.json()["finalStatus"] == {"status": "not recovered", "reason": f"The trouble is still there. Failed requests: {claim}", "request": "Completed"}
    assert "larger share" not in m.text.split("## 10.")[0]
    assert a.get(base(a)).json()["requests"][0]["verifications"][-1] == v and "larger share" in v["content"]["reason"]  # the stored record is unchanged


def test_one_better_service_beside_an_unchanged_one_is_partly():
    row = lambda s, state: {"service": s, "signal": "errors", "label": "failed requests", "state": state}
    got = verify._verdict([row("pay", "gone"), row("api", "still there")], [], [], ["pay", "api"], {"pay": _numbers(HALF, GOOD), "api": _numbers(HALF, HALF)})
    assert got == ("partially recovered", "Part of the trouble is over or less, but trouble remains: api (failed requests).")
    assert verify._verdict([row("pay", "gone"), row("api", "still there")], [], [], ["pay", "api"], {"pay": _numbers(HALF, GOOD), "api": _numbers(HALF, ALL)})[0] == "not recovered"


def test_a_relapse_inside_the_window_is_no_recovery(shop):
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 4 * MIN, 4)
    traffic(a, a.at + 4 * MIN, a.at + 6 * MIN, 4, fail=2)
    assert checked(a, q)["verdict"] != "recovered"


def test_new_trouble_is_no_full_recovery(shop):
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, slow=2)
    v = checked(a, q)
    assert v["verdict"] == "partially recovered" and v["content"]["newTrouble"]


@pytest.mark.parametrize("until,services", [(0, CALLS), (2, CALLS), (6, ("api-gateway",))])
def test_missing_telemetry_is_never_a_recovery(shop, until, services):
    """Nothing at all, telemetry that stops halfway, and a target that stays silent."""
    a, _ = shop
    q = executed(a)
    if until:
        traffic(a, a.at + 5 * SEC, a.at + until * MIN, 4, services=services)
    v = checked(a, q)
    assert v["verdict"] == "insufficient evidence" and "Missing telemetry is not a recovery" in v["content"]["reason"]


def test_trouble_that_was_over_before_the_action_proves_nothing(shop):
    a, _ = shop
    q = executed(a)
    a.sql("DELETE FROM telemetry_records WHERE org_id=%s AND ts >= %s", a.org, a.at - 6 * MIN)
    traffic(a, a.at - 6 * MIN, a.at + 6 * MIN, 4)
    v = checked(a, q)
    assert v["verdict"] == "insufficient evidence" and "before the action did not show the trouble" in v["content"]["reason"]


def test_too_early_and_only_after_an_execution(shop):
    a, _ = shop
    q = ready(a)
    assert a.post(f"{base(a)}/{q['id']}/recovery").json()["code"] == "nothing_to_check"
    execute(a, a, q)
    r = a.post(f"{base(a)}/{q['id']}/recovery")
    assert r.status_code == 425 and 250 < int(r.headers["retry-after"]) < 340 and r.json()["checkFrom"]


def test_a_later_check_keeps_the_earlier_one(shop):
    a, _ = shop
    q = executed(a)
    first = checked(a, q)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4)  # arrived late
    r = a.post(f"{base(a)}/{q['id']}/recovery").json()["verifications"]
    assert [v["verdict"] for v in r] == ["insufficient evidence", "recovered"] and r[0] == first


def test_other_companies_telemetry_is_not_used(shop):
    a, b = shop
    q = executed(a)
    theirs = connect(b, "lab")
    put(a.url, b.org, theirs["id"], [span("payment-service", a.at + (20 + 3 * i) * SEC, 90_000 + i, 90_000 + i, code=200) for i in range(90)], environment="lab")
    assert checked(a, q)["verdict"] == "insufficient evidence"


def test_the_restart_of_the_traffic_uses_the_same_rules_as_the_investigation():
    assert verify.RULES["abnormal"]["failures"] == 3 and verify.RULES["minimumRequests"] == 10 and ACTIONS["restart-service"].window_s == 300


# ---------- report ----------

def test_the_report_tells_the_whole_story(shop):
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4)
    checked(a, q)
    url = f"{base(a)}/{q['id']}/report"
    r = a.get(url).json()
    assert r["finalStatus"]["status"] == "recovered" and r["decisions"]["decision"] == "approved" and r["decisions"]["diagnosis"]["by"] == a.email
    kinds = [r[k]["kind"] for k in ("observedFacts", "investigation", "recommendation", "decisions", "dryRun", "execution", "verification")]
    assert len(set(kinds)) == 7 and kinds[4:6] == ["simulation, nothing was changed", "really executed in the isolated test shop"]
    assert [e["action"] for e in r["audit"]] == ["investigation_run", "confirm", "remediation_requested", "remediation_approved", "remediation_dry_run", "remediation_started", "remediation_finished", "remediation_verified"]
    assert "The same person requested and approved the action." in r["limitations"] and any("can come back" in x for x in r["remainingRisks"])
    m = a.get(url + "?format=md")
    assert m.headers["content-type"].startswith("text/markdown") and "attachment" in m.headers["content-disposition"]
    for n, title in enumerate(("Observed facts", "Conclusion of the investigation", "Recommendation and risk", "Decisions of people", "Dry run", "Execution", "Recovery check", "Remaining risks", "Limits of this report", "Audit log"), 1):
        assert f"## {n}. {title}" in m.text
    assert "*Simulation, nothing was changed.*" in m.text and "*Really executed in the isolated test shop.*" in m.text and "(in normal times: 0" in m.text and "failed (before:" not in m.text.split("## 7")[1]
    assert "**Recovered**" in m.text and TOKEN not in m.text and a.get(url + "?format=pdf").status_code == 400


ENDED = re.compile(r"trouble ended|trouble is over|trouble that returns|normal again|repaired|It can come back", re.I)


@pytest.mark.parametrize("fail,status,first,risk", [
    (0, "recovered", "The telemetry shows that the trouble ended after the action. It does not prove that the action was the reason.", "The reason behind the failure is not repaired"),
    (8, "partially recovered", "The telemetry shows an improvement after the action, but trouble remains. This is not a complete recovery", "Trouble remains."),
    (2, "not recovered", "The telemetry still shows trouble after the action.", "The trouble is not over."),
    (None, "insufficient evidence", "The telemetry is not enough to say what happened to the trouble after the action.", "It is not known whether the trouble is over."),
])
def test_the_words_of_the_report_fit_the_result(shop, fail, status, first, risk):
    a, _ = shop
    q = executed(a)
    if fail is not None:
        traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, fail=fail)
    v = checked(a, q)
    r, m = a.get(f"{base(a)}/{q['id']}/report").json(), a.get(f"{base(a)}/{q['id']}/report?format=md").text
    assert v["verdict"] == r["finalStatus"]["status"] == r["verification"]["verdict"] == status and f"| **Final status** | **{status.capitalize()}**." in m
    assert r["limitations"][0].startswith(first) and r["remainingRisks"][0].startswith(risk) and v["content"]["limits"] == r["limitations"][:2]
    assert f"- {first}" in m and f"- {risk}" in m
    others = [x for k, both in verify.MEANS.items() if k != status for x in both if x not in verify.MEANS[status]]
    assert not [x for x in others if x in m]
    if status in ("not recovered", "insufficient evidence"):
        said = [r["finalStatus"]["reason"], *r["limitations"], r["remainingRisks"][0].replace("whether the trouble is over", "")]
        assert not [x for x in said if ENDED.search(x)] and "Better" not in r["finalStatus"]["reason"]
    if status == "partially recovered":
        assert "trouble remains" in r["finalStatus"]["reason"] and "trouble ended" not in m


def test_a_report_of_an_old_check_does_not_repeat_its_wrong_sentence(shop, monkeypatch):
    """Checks of version 1 are stored with the sentences of a recovery. They cannot be changed, but the report must not repeat them."""
    a, _ = shop
    q = executed(a)
    traffic(a, a.at + 5 * SEC, a.at + 6 * MIN, 4, fail=2)
    with monkeypatch.context() as old:
        old.setitem(verify.MEANS, verify.NOT, verify.MEANS[verify.RECOVERED])
        v = checked(a, q)
    assert v["verdict"] == "not recovered" and "trouble ended" in v["content"]["limits"][0]
    r = a.get(f"{base(a)}/{q['id']}/report").json()
    assert r["limitations"][:2] == list(verify.MEANS[verify.NOT]) and "trouble ended" not in a.get(f"{base(a)}/{q['id']}/report?format=md").text
    assert a.get(base(a)).json()["requests"][0]["verifications"][-1] == v  # the stored record is unchanged


def test_a_report_without_the_later_steps_says_so(shop):
    a, _ = shop
    investigated(a)
    q = decide(a, a, ask(a), "reject", "not | now <b>").json()
    m = a.get(f"{base(a)}/{q['id']}/report?format=md").text
    assert "**Nothing executed**" in m and "There was no dry run." in m and "Nothing was executed." in m and "not \\| now &lt;b>" in m


# ---------- an incident without stored telemetry, and no login ----------

def test_pasted_incidents_have_no_remediation(shop):
    a, _ = shop
    a.iid = incident(a)
    r = a.get(base(a))
    assert r.status_code == 409 and r.json()["code"] == "no_telemetry"


def test_without_login_nobody_can_act(shop, monkeypatch):
    a, _ = shop
    from fastapi.testclient import TestClient

    from app.tenancy import ORIGINAL_ORG
    monkeypatch.delenv("AEGIS_REQUIRE_AUTH")
    nobody = TestClient(a.app)
    a.sql("UPDATE incidents SET title=title")  # nothing of company A is visible either
    assert nobody.get(base(a)).status_code == 404 and ORIGINAL_ORG
    with pytest.raises(Exception, match="Sign in first"):
        workflow.request(type("C", (), {"user_id": None, "email": None, "org_id": ORIGINAL_ORG})(), {"id": "x"}, {})


# ---------- refused attempts in the audit log ----------

def refusals(org_sql, org):
    return org_sql("SELECT incident_id, actor, detail, created_at > now() - interval '1 minute' FROM audit_log WHERE org_id=%s AND action='remediation_refused' ORDER BY created_at, id", org)


def test_every_refused_attempt_is_recorded(shop, monkeypatch):
    a, _ = shop
    investigated(a)
    q, sha = ask(a), recommended(a)["sha256"]
    url = f"{base(a)}/{q['id']}"
    ghost = f"{base(a)}/{uuid.uuid4()}"
    n = [len(refusals(a.sql, a.org))]

    def no(r, status, step, *words):
        assert r.status_code == status, r.text
        rows = refusals(a.sql, a.org)
        n[0] += 1
        assert len(rows) == n[0], (step, rows[-2:])
        incident_id, actor, detail, recent = rows[-1]
        assert incident_id == a.iid and actor == a.email and recent and detail.startswith(f"{step} refused: {r.json()['error']} (code {r.json()['code']}, role owner"), detail
        assert all(w in detail for w in words), detail

    mine = f"request {q['id']}"
    no(a.post(base(a), json={"recommendationSha256": "0" * 64}), 409, "request")
    no(a.post(base(a), json={"recommendationSha256": sha}), 409, "request")
    no(a.post(base(a), content=b"no json"), 400, "request")
    no(decide(a, a, q, reason=" "), 400, "decide", "decision approve", mine)
    no(decide(a, a, q, "maybe <b>"), 400, "decide", mine)
    assert "maybe" not in refusals(a.sql, a.org)[-1][2]  # what was sent is not repeated
    no(a.post(f"{url}/decision", json={"decision": ["approve"], "reason": "a reason", "revision": 1}), 400, "decide", mine)
    no(decide(a, a, q, "reject", revision=9), 409, "decide", "decision reject", mine)
    no(execute(a, a, q), 409, "execute", mine)
    no(execute(a, a, q, confirm="order-service"), 400, "execute", mine)
    no(a.post(f"{url}/execute", content=b"[]"), 400, "execute", mine)
    no(a.post(f"{url}/recovery"), 409, "recovery check", mine)
    no(a.post(f"{ghost}/execute", json={}), 404, "execute")
    no(a.post(f"{base(a)}/not-an-id/dry-run"), 404, "dry run")
    assert "request " not in refusals(a.sql, a.org)[-2][2].split("(")[1]
    q = dry(a, a, decide(a, a, q).json()).json()
    with monkeypatch.context() as m:
        m.setattr(workflow, "RUNS_PER_HOUR", 0)
        no(dry(a, a, q), 429, "dry run", "code too_many", mine)
        no(execute(a, a, q), 429, "execute", "code too_many", mine)
    assert execute(a, a, q).status_code == 200
    no(a.post(f"{url}/recovery"), 425, "recovery check", "code too_early", mine)
    for path in (base(a), f"/api/decisions?incidentId={a.iid}", f"{url}/report", f"{url}/report?format=md"):
        assert a.get(path).status_code == 200
    assert len(refusals(a.sql, a.org)) == n[0]  # reading adds nothing
    assert sum(x[0] == "remediation_refused" for x in log_of(a)) == n[0]


def test_attempts_without_the_right_are_recorded(shop, app):  # noqa: F811
    a, _ = shop
    investigated(a)
    q = ask(a)
    people = {r: join(app, a, r, r) for r in ("developer", "auditor")}
    calls = {"request": lambda p: p.post(base(a), json={"recommendationSha256": "x"}), "decide": lambda p: decide(p, a, q), "dry run": lambda p: dry(p, a, q), "execute": lambda p: execute(p, a, q), "recovery check": lambda p: p.post(f"{base(a)}/{q['id']}/recovery")}
    for call in calls.values():
        assert call(people["auditor"]).status_code == 403
    got = [(x[1], x[2]) for x in log_of(a) if x[0] == "remediation_refused"]
    assert len(got) == 5 and all(d.startswith(f"{s} refused: Your role (Auditor") and "code forbidden, role auditor" in d and who == people["auditor"].email for s, (d, who) in zip(calls, got))
    assert all((f"request {q['id']}" in d) == (s != "request") for s, (d, _) in zip(calls, got))
    assert [calls[s](people["developer"]).status_code for s in ("decide", "execute")] == [403, 403]
    assert [x[2] for x in log_of(a) if x[0] == "remediation_refused"][5:] == [people["developer"].email] * 2
    assert a.get(base(a)).json()["requests"][0]["state"] == "pending" and a.containers.restarts == []


def test_a_refused_attempt_at_another_company_stays_in_the_own_log(shop):
    a, b = shop
    q = ready(a)
    before = a.sql("SELECT count(*) FROM audit_log WHERE org_id='ORG'")
    mine = reported(b, a.start, environment="lab")
    body = {"revision": q["revision"], "confirm": "payment-service", "decision": "approve", "reason": "a reason"}
    for path in (f"{base(a)}/{q['id']}/execute", f"/api/incidents/{mine}/remediation/{q['id']}/decision"):
        assert b.post(path, json=body).status_code == 404
    assert a.sql("SELECT count(*) FROM audit_log WHERE org_id='ORG'") == before  # nothing in the log of company A
    first, second = refusals(a.sql, b.org)
    assert first[:2] == (None, b.email) and "no such incident in this company" in first[2] and second[0] == mine
    assert not [x for x in (a.iid, q["id"], a.org, a.email, "payment-service") if x in first[2] + second[2]]
    assert b.post(f"{base(a)}/{q['id']}/execute", json=body, headers={"x-aegis-org": a.org}).status_code == 403  # naming the company does not help
    assert a.sql("SELECT count(*) FROM audit_log WHERE org_id='ORG'") == before


DEEP = 100_000
BROKEN = {  # name: (what is sent as the reason of a decision, or the whole body as bytes; a word of the answer)
    "zero character": ("SECRET-1\x00abc", "cannot be stored"),
    "half a character": ("SECRET-1\ud800abc", "cannot be stored"),
    "terminal command": ("SECRET-1\x1b[2J", "cannot be stored"),
    "nested reason": ([["SECRET-1"]], "must not be nested"),
    "reason with fields": ({"a": "SECRET-1"}, "must not be nested"),
    "deep list": (b"[" * DEEP, "nested too deeply"),
    "deep and complete": (b'{"reason":' + b"[" * DEEP + b"]" * DEEP + b"}", "nested too deeply"),
    "deep objects": (b'{"a":' * 40_000 + b"1" + b"}" * 40_000, "nested too deeply"),
    "no UTF-8": (b'\xff\xfe{"reason":"SECRET-1"}', "invalid JSON"),
    "a very long number": (b'{"decision":"approve","reason":"SECRET-1","revision":' + b"9" * 5000 + b"}", "invalid JSON"),
}


@pytest.mark.parametrize("sent,word", BROKEN.values(), ids=BROKEN)
def test_a_malformed_body_is_refused_and_recorded(shop, sent, word):
    """No server error, nothing decided or executed, one short entry in the log, and nothing of what was sent is in it."""
    a, _ = shop
    investigated(a)
    q = ask(a)
    url, n = f"{base(a)}/{q['id']}", len(refusals(a.sql, a.org))
    for path, step in ((f"{url}/decision", "decide"), (f"{url}/execute", "execute"), (base(a), "request")):
        body = sent if isinstance(sent, bytes) else json.dumps({"decision": "approve", "reason": sent, "revision": q["revision"], "confirm": sent, "recommendationSha256": sent}).encode()
        r = a.post(path, content=body, headers={"content-type": "application/json"})
        assert r.status_code == 400 and word in r.json()["error"] and "SECRET" not in r.text, r.text
        n += 1
        rows = refusals(a.sql, a.org)
        assert len(rows) == n and rows[-1][:2] == (a.iid, a.email) and rows[-1][2].startswith(f"{step} refused: {r.json()['error']} (code invalid, role owner")
        assert (f"request {q['id']}" in rows[-1][2]) == (step != "request") and "SECRET" not in rows[-1][2] and len(rows[-1][2]) < 300
    now = a.get(base(a)).json()["requests"][0]
    assert (now["state"], now["revision"], now["execution"]) == ("pending", q["revision"], None) and a.containers.restarts == []


def test_a_normal_reason_in_any_language_is_still_accepted(shop):
    a, _ = shop
    investigated(a)
    text = "Zeile eins\r\n\tline two: कारण स्पष्ट है, 原因, 👩\u200d🔧"
    r = decide(a, a, ask(a), reason=text)
    assert r.status_code == 200 and r.json()["decisionReason"] == " ".join(text.split())


def test_what_stays_out_of_the_log(shop, app):  # noqa: F811
    """On purpose: no login, a company the person is not in, and bodies over the size limit. They are refused before a step or a company is known."""
    from fastapi.testclient import TestClient

    a, b = shop
    investigated(a)
    q = ask(a)
    url, n = f"{base(a)}/{q['id']}/execute", a.sql("SELECT count(*) FROM audit_log")
    assert TestClient(app).post(url, content=b"[" * DEEP).status_code == 401
    assert b.post(url, content=b"[" * DEEP, headers={"x-aegis-org": a.org}).status_code == 403
    assert a.post(url, content=b'{"confirm":"' + b"x" * 300_000 + b'"}').status_code == 413
    assert a.sql("SELECT count(*) FROM audit_log") == n and a.containers.restarts == []


def test_a_malformed_body_from_an_auditor_is_refused_for_the_role(shop, app):  # noqa: F811
    a, _ = shop
    investigated(a)
    q, auditor = ask(a), join(app, a, "auditor", "auditor")
    assert auditor.post(f"{base(a)}/{q['id']}/decision", content=b"[" * DEEP).status_code == 403
    assert "code forbidden, role auditor" in refusals(a.sql, a.org)[-1][2]


def test_the_refusals_cannot_be_changed_and_are_in_the_report(shop):
    a, _ = shop
    q = ready(a)
    assert execute(a, a, q, confirm="wrong").status_code == 400
    for sql in ("UPDATE audit_log SET detail='x' WHERE action='remediation_refused' AND org_id='ORG'", "DELETE FROM audit_log WHERE action='remediation_refused' AND org_id='ORG'"):
        with pytest.raises(psycopg.Error, match="append-only"):
            a.sql(sql)
    r = a.get(f"{base(a)}/{q['id']}/report").json()
    assert any(e["action"] == "remediation_refused" and "Type the name of the target" in e["detail"] and e["actor"] == a.email for e in r["audit"])


def test_a_refusal_stays_a_refusal_without_the_log(shop, monkeypatch):
    a, _ = shop
    q = ready(a)

    def broken(*_, **__):
        raise psycopg.OperationalError("the database is away")

    monkeypatch.setattr(repo, "add_audit", broken)
    assert execute(a, a, q, confirm="wrong").status_code == 400 and a.containers.restarts == []


# ---------- the database refuses by itself ----------

def test_the_database_is_a_second_line_of_defence(shop):
    a, b = shop
    q = ready(a)
    def refused(sql, *p, word=""):
        with pytest.raises(psycopg.Error, match=word), psycopg.connect(a.url) as c:
            c.execute(sql, p)
    new = "INSERT INTO remediation_runs (id,request_id,org_id,incident_id,environment,kind,state,operator,operator_id,deadline_at) VALUES (gen_random_uuid(),%s,%s,%s,%s,'execution','running','x',gen_random_uuid(),now() + interval '1 minute')"
    refused(new, q["id"], a.org, a.iid, "lab", word="without a valid approval")
    refused(new, q["id"], a.org, a.iid, "other", word="environment of its request")
    refused(new.replace("'execution','running'", "'dry-run','passed'").replace("deadline_at)", "ended_at)"), q["id"], b.org, a.iid, "lab", word="foreign key")
    refused("UPDATE remediation_requests SET state='completed', revision=revision+1 WHERE id=%s", q["id"], word="cannot go from approved to completed")
    refused("UPDATE remediation_requests SET target='order-service', revision=revision+1 WHERE id=%s", q["id"], word="cannot be changed")
    refused("UPDATE remediation_requests SET decision_reason='other', state='executing', revision=revision+1 WHERE id=%s", q["id"], word="decision cannot be changed")
    refused("UPDATE remediation_requests SET state='executing' WHERE id=%s", q["id"], word="somebody else")
    refused("DELETE FROM remediation_requests WHERE id=%s", q["id"], word="cannot be deleted")
    refused("DELETE FROM remediation_runs WHERE request_id=%s", q["id"], word="cannot be deleted")
    refused("UPDATE remediation_runs SET state='blocked' WHERE request_id=%s", q["id"], word="finished run")
    refused("TRUNCATE remediation_requests CASCADE", word="cannot be")
    refused("INSERT INTO remediation_requests (id,org_id,incident_id,investigation_id,hypothesis_index,action_id,target,environment,risk,recommendation,recommendation_sha256,requested_by,requested_by_id,state) SELECT gen_random_uuid(),org_id,incident_id,investigation_id,0,'x','y','lab','low',recommendation,recommendation_sha256,'x',requested_by_id,'approved' FROM remediation_requests WHERE id=%s", q["id"], word="starts as pending")
    refused("INSERT INTO remediation_requests (id,org_id,incident_id,investigation_id,hypothesis_index,action_id,target,environment,risk,recommendation,recommendation_sha256,requested_by,requested_by_id) SELECT gen_random_uuid(),%s,incident_id,investigation_id,0,'x','y','lab','low',recommendation,recommendation_sha256,'x',requested_by_id FROM remediation_requests WHERE id=%s", b.org, q["id"], word="foreign key")
    run_id = q["dryRuns"][0]["id"]
    refused("INSERT INTO remediation_verifications (id,run_id,request_id,org_id,incident_id,verdict,content,sha256,checked_by) VALUES (gen_random_uuid(),%s,%s,%s,%s,'recovered','{}',encode(sha256('{}'),'hex'),'x')", run_id, q["id"], a.org, a.iid, word="after a finished execution")
    execute(a, a, q)
    assert a.sql("SELECT count(*) FROM remediation_runs WHERE kind='execution' AND request_id=%s", q["id"])[0][0] == 1


def test_nothing_in_the_package_can_run_a_command():
    folder = Path(remediation.__file__).parent
    for f in [*folder.glob("*.py"), folder.parent / "remediation_routes.py"]:
        text = f.read_text(encoding="utf8")
        assert not re.search(r"\b(subprocess|os\.system|popen|eval\(|exec\(|shell=|paramiko|kubernetes|boto3|gemini)\b", text, re.I), f.name
        assert ("httpx" in text) == (f.name == "executor.py"), f.name  # one way out
        assert "telemetry_re" + "cords" not in text, f.name  # telemetry is read through the reader of the investigations
