import psycopg
import pytest
from fastapi.testclient import TestClient

from app import config, db


@pytest.fixture()
def client(test_db_url, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.setenv("AEGIS_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from app import main

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    with TestClient(main.app) as c:
        yield c


def test_migrations_and_seed(client, test_db_url):
    inc = client.get("/api/investigate").json()
    assert {i["id"] for i in inc["incidents"]} >= {"inc-checkout-latency", "inc-cart-oom"}
    assert db.migrate(test_db_url) == []  # idempotent
    with psycopg.connect(test_db_url) as c:
        tables = {r[0] for r in c.execute("select table_name from information_schema.tables where table_schema='public'")}
    assert {"incidents", "telemetry_items", "investigations", "decisions", "audit_log", "eval_runs"} <= tables


def test_investigate_returns_redacted_telemetry_no_ground_truth_and_persists(client, test_db_url):
    r = client.post("/api/investigate", json={"incidentId": "inc-checkout-latency"}).json()
    assert r["mode"] == "offline-heuristic" and r["hypotheses"][0]["service"] == "paymentservice"
    blob = str(r)
    assert "sk_live" not in blob and "jane.doe" not in blob and "groundTruth" not in blob
    with psycopg.connect(test_db_url) as c:
        assert c.execute("select count(*) from investigations").fetchone()[0] >= 1
        assert c.execute("select count(*) from audit_log where action='investigation_run'").fetchone()[0] >= 1


def test_stream_emits_steps_then_result(client):
    with client.stream("POST", "/api/investigate?stream=1", json={"incidentId": "inc-cart-oom"}) as r:
        lines = [__import__("json").loads(l) for l in r.iter_lines() if l]
    types = [l["type"] for l in lines]
    assert types[0] == "step" and types[-1] == "result" and types.count("step") >= 4


def test_submit_validation_and_flow(client):
    assert client.post("/api/incidents", json={"title": "", "alerts": []}).status_code == 400
    s = client.post("/api/incidents", json={"title": "T", "alerts": "a", "telemetryText": "10:02:14 [log] pay: ERROR x\nbad"}).json()
    assert s["parsedItems"] == 1 and s["skippedLines"] == 1
    iid = s["incident"]["id"]
    assert client.post("/api/investigate", json={"incidentId": iid}).status_code == 200


def test_server_enforced_gate_and_audit(client):
    iid = "inc-checkout-latency"
    client.post("/api/investigate", json={"incidentId": iid})
    assert client.post("/api/decisions", json={"incidentId": iid, "action": "approve"}).status_code == 409
    assert client.post("/api/decisions", json={"incidentId": iid, "action": "correct"}).status_code == 400
    assert client.post("/api/recovery", json={"incidentId": iid, "service": "paymentservice"}).status_code == 409
    assert client.post("/api/decisions", json={"incidentId": iid, "action": "confirm", "title": "t"}).json()["state"] == "confirmed"
    assert client.post("/api/decisions", json={"incidentId": iid, "action": "approve"}).json()["state"] == "approved"
    assert client.post("/api/decisions", json={"incidentId": iid, "action": "block"}).status_code == 409
    rec = client.post("/api/recovery", json={"incidentId": iid, "service": "paymentservice", "afterText": "10:20:00 [span] paymentservice: Charge = 90"}).json()
    assert rec["report"]["verdict"] == "recovered"
    entries = client.get(f"/api/decisions?incidentId={iid}").json()["entries"]
    assert [e["action"] for e in entries][-4:] == ["investigation_run", "confirm", "approve", "recovery_check"]
    # a new run resets the gate
    client.post("/api/investigate", json={"incidentId": iid})
    assert client.get(f"/api/decisions?incidentId={iid}").json()["state"] == "no-diagnosis"


def test_correct_and_block_paths(client):
    iid = "inc-cart-oom"
    client.post("/api/investigate", json={"incidentId": iid})
    r = client.post("/api/decisions", json={"incidentId": iid, "action": "correct", "correction": {"service": "redis", "cause": "evictions"}}).json()
    assert r["state"] == "corrected" and r["entry"]["correction"]["service"] == "redis"
    assert client.post("/api/decisions", json={"incidentId": iid, "action": "block"}).json()["state"] == "blocked"


def test_audit_log_is_append_only(client, test_db_url):
    client.post("/api/investigate", json={"incidentId": "inc-cart-oom"})
    with psycopg.connect(test_db_url) as c:
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute("update audit_log set detail='tampered'")
    with psycopg.connect(test_db_url) as c:
        with pytest.raises(psycopg.errors.RaiseException):
            c.execute("delete from audit_log")


def test_import_collected_skips_submitted_and_bad_files(test_db_url, tmp_path):
    import json
    from app import repo

    good = {"id": "col-1", "title": "c", "window": "w", "alerts": ["a"], "telemetry": [{"id": "l1", "kind": "log", "service": "ad", "ts": "0", "text": "x"}], "groundTruth": {"faultId": "F01", "type": "t", "rootCauseService": "ad"}}
    (tmp_path / "col-1.json").write_text(json.dumps(good))
    (tmp_path / "submitted-x.json").write_text(json.dumps({**good, "id": "x"}))
    (tmp_path / "bad.json").write_text("{not json")
    with db.connect(test_db_url) as c:
        assert repo.import_collected(c, tmp_path) == 1
        c.commit()
        inc = repo.get_incident(c, None, "col-1")
    assert inc["source"] == "collected" and inc["groundTruth"]["rootCauseService"] == "ad"


def test_stats_endpoint_reports_sizes_retries_failures(client):
    client.post("/api/investigate", json={"incidentId": "inc-checkout-latency"})
    s = client.get("/api/stats").json()
    assert s["runs"] >= 1 and s["failed_runs"] == 0 and s["max_items_in"] >= 15 and s["avg_tokens_sent"] > 0
