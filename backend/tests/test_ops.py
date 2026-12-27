"""Alert webhook, audit export, redaction coverage and the model field allow-list. Real PostgreSQL, no Gemini calls."""
import json

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import config, core, gemini, guard, investigate, webhook

# Built at run time so that no secret-shaped literal sits in the repository (see harness/secret-scan.mjs).
FAKE = {
    "aws": "AKIA" + "ABCDEFGH12345678",
    "google": "AIza" + "x" * 35,
    "github": "ghp_" + "a1" * 18,
    "jwt": ".".join(["eyJ" + "a" * 12, "b" * 12, "c" * 12]),
    "pem": "-----BEGIN " + "PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----",
}


@pytest.mark.parametrize("name", list(FAKE))
def test_redacts_token_formats(name):
    out = core.redact(f"leaked {FAKE[name]} here")
    assert FAKE[name] not in out and "[REDACTED" in out and out.endswith(" here")


def test_redacts_connection_strings_and_assignments_but_not_ordinary_text():
    out = core.redact("dsn=postgres://admin:s3cretpw@db:5432/app password=hunter22 AUTH_TOKEN: abcdef12 {\"api_key\":\"zzzz9999\"}")
    for secret in ("s3cretpw", "hunter22", "abcdef12", "zzzz9999"):
        assert secret not in out
    assert "postgres://[REDACTED]@db:5432/app" in out and core.redact(out) == out
    for plain in ("tokens: 907 in", "password reset failed for user", "GET http://payment:8080/charge 200", "secretName missing"):
        assert core.redact(plain) == plain


def test_only_allow_listed_fields_reach_the_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)
    seen = []

    def fake(prompt, key, model):
        seen.append(prompt)
        return gemini.GeminiReply("[]", 1, 1)

    item = {"id": "l1", "kind": "log", "service": "pay", "ts": "0", "text": "ERROR x", "customerName": "Zed Example", "labels": {"pod": "private-pod-7"}}
    investigate.investigate({"id": "i", "alerts": ["a"], "window": "w", "telemetry": [item], "groundTruth": {"rootCauseService": "SECRET-TRUTH"}}, gemini=fake)
    assert "ERROR x" in seen[0]
    for hidden in ("Zed Example", "private-pod-7", "SECRET-TRUTH", "customerName"):
        assert hidden not in seen[0]


PAYLOAD = {
    "version": "4",
    "groupKey": "{}:{alertname=\"HighLatency\"}",
    "commonLabels": {"alertname": "HighLatency"},
    "alerts": [
        {"status": "firing", "startsAt": "2026-12-13T10:02:00Z", "labels": {"alertname": "HighLatency", "service": "checkout"}, "annotations": {"summary": "p95 above 2s, contact ops@example.com"}},
        {"status": "firing", "startsAt": "2026-12-13T10:03:00Z", "labels": {"alertname": "HighLatency", "service": "checkout"}},
        {"status": "firing", "startsAt": "2026-12-13T10:03:30Z", "labels": {"alertname": "ErrorRate", "service": "payment"}},
        {"status": "resolved", "labels": {"alertname": "Old", "service": "cart"}},
    ],
}


def test_alerts_are_grouped_and_redacted():
    built = webhook.build_incident(PAYLOAD)
    assert built["received"] == 3
    assert built["incident"]["alerts"] == ["checkout: HighLatency (x2) - p95 above 2s, contact [REDACTED_EMAIL]", "payment: ErrorRate"]
    assert built["incident"]["title"] == "HighLatency (3 alert(s), 2 service(s))"
    assert webhook.build_incident({"alerts": []})["incident"] is None
    assert webhook.build_incident({"nope": 1})["ok"] is False


@pytest.fixture()
def client(test_db_url, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("AEGIS_PUBLIC", raising=False)
    monkeypatch.delenv("AEGIS_WEBHOOK_TOKEN", raising=False)
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "0")
    guard.limiter.reset()
    from app import main

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    with TestClient(main.app) as c:
        yield c
    guard.limiter.reset()


HOOK = "/api/webhooks/alertmanager"


def test_webhook_is_off_without_a_token_and_checks_it_when_on(client, monkeypatch):
    assert client.post(HOOK, json=PAYLOAD).status_code == 404
    monkeypatch.setenv("AEGIS_WEBHOOK_TOKEN", "hook-test-token")
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "1")  # a machine caller has no session: the bearer token is what counts
    assert client.post(HOOK, json=PAYLOAD).status_code == 401
    assert client.post(HOOK, json=PAYLOAD, headers={"authorization": "Bearer wrong"}).status_code == 401
    head = {"authorization": "Bearer hook-test-token"}
    first = client.post(HOOK, json=PAYLOAD, headers=head)
    again = client.post(HOOK, json=PAYLOAD, headers=head)
    assert first.status_code == 201 and first.json()["created"] is True
    assert again.status_code == 200 and again.json()["incidentId"] == first.json()["incidentId"] and again.json()["created"] is False
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "0")
    assert first.json()["incidentId"] in {i["id"] for i in client.get("/api/investigate").json()["incidents"]}
    r = client.post("/api/investigate", json={"incidentId": first.json()["incidentId"]}).json()
    assert r["mode"] == "no-data" and r["hypotheses"] == []  # alerts alone are not evidence


def test_submitted_alerts_are_redacted_before_storage(client, test_db_url):
    s = client.post("/api/incidents", json={"title": "mail bob@example.com", "alerts": "password=hunter22 rejected"}).json()
    assert "bob@" not in s["incident"]["title"] and "hunter22" not in s["incident"]["alerts"][0]


def test_audit_export_json_and_csv(client):
    iid = "inc-checkout-latency"
    client.post("/api/investigate", json={"incidentId": iid})
    client.post("/api/decisions", json={"incidentId": iid, "action": "confirm", "title": "=HYPERLINK(1)"})
    j = client.get(f"/api/audit/export?incidentId={iid}")
    assert "attachment" in j.headers["content-disposition"] and j.json()["entries"][-1]["action"] == "confirm"
    c = client.get(f"/api/audit/export?incidentId={iid}&format=csv")
    assert c.headers["content-type"].startswith("text/csv") and c.text.splitlines()[0] == "at,incidentId,action,actor,detail,hypothesisIndex,correction"
    assert client.get("/api/audit/export").status_code == 400
    assert client.get("/api/audit/export?incidentId=nope").status_code == 404
    assert client.get(f"/api/audit/export?incidentId={iid}&format=xml").status_code == 400
    assert client.get("/api/stats").json()["redacted_items"] >= 1


def test_index_migration_applied(client, test_db_url):
    with psycopg.connect(test_db_url) as c:
        names = {r[0] for r in c.execute("select indexname from pg_indexes where schemaname='public'")}
    assert {"investigations_incident_idx", "investigations_created_idx", "decisions_incident_idx", "eval_runs_at_idx"} <= names


def test_severity_is_reported_and_never_calculated(client, monkeypatch):
    listed = lambda: {i["id"]: i for i in client.get("/api/investigate").json()["incidents"]}
    send = lambda **k: client.post("/api/incidents", json={"title": "t", "alerts": "pay: every request fails"} | k)
    said, silent = send(severity="high").json()["incident"], send().json()["incident"]
    assert (said["severity"], silent["severity"]) == ("high", None)
    assert (listed()[said["id"]]["severity"], listed()[silent["id"]]["severity"]) == ("high", None)
    assert "severity" not in listed()["inc-checkout-latency"]  # a sample has no reporter
    for bad in ("urgent", "HIGH", 1, ["high"], {"a": 1}, True):
        r = send(severity=bad)
        assert r.status_code == 400 and "severity must be" in r.json()["error"], bad
    monkeypatch.setenv("AEGIS_WEBHOOK_TOKEN", "hook-test-token")
    alert = lambda name, **k: {"status": "firing", "labels": {"alertname": name, "service": "pay"} | k, "annotations": {}}
    for n, (alerts, want) in enumerate([([alert("a", severity="warning"), alert("b", severity="page")], "critical"), ([alert("c", severity="purple")], None), ([alert("d")], None), ([alert("e", severity="Info")], "low"),
                                        ([alert("f", severity="info"), alert("g", severity="critical") | {"status": "resolved"}], "low")]):
        r = client.post(HOOK, json={"groupKey": f"severity-{n}", "alerts": alerts}, headers={"authorization": "Bearer hook-test-token"})
        assert r.status_code == 201, r.text
        assert listed()[r.json()["incidentId"]]["severity"] == want, alerts
