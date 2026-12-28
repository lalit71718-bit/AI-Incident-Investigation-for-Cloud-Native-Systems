"""The set-up page: what is connected, and what is still missing."""
import json
import time

import psycopg
import pytest
from test_live_checks import HOOK, net  # noqa: F401  (net is a fixture)
from test_tenancy import app, join, person  # noqa: F401  (app is a fixture)

from app import detection


def send(who, key, service="payment", environment="test", signals=("logs", "traces", "metrics")):
    now, res = str(time.time_ns()), {"attributes": [{"key": k, "value": {"stringValue": v}} for k, v in (("service.name", service), ("deployment.environment.name", environment))]}
    bodies = {
        "logs": {"resourceLogs": [{"resource": res, "scopeLogs": [{"logRecords": [{"timeUnixNano": now, "body": {"stringValue": "paid"}}]}]}]},
        "traces": {"resourceSpans": [{"resource": res, "scopeSpans": [{"spans": [{"traceId": "a" * 32, "spanId": "b" * 16, "name": "GET /pay", "kind": 2, "startTimeUnixNano": now, "endTimeUnixNano": now}]}]}]},
        "metrics": {"resourceMetrics": [{"resource": res, "scopeMetrics": [{"metrics": [{"name": "up", "gauge": {"dataPoints": [{"timeUnixNano": now, "asDouble": 1}]}}]}]}]},
    }
    return [who.post(f"/api/otlp/v1/{s}", content=json.dumps(bodies[s]), headers={"authorization": f"Bearer {key}", "content-type": "application/json"}).status_code for s in signals]


def connect(who, **more):
    r = who.post("/api/telemetry/connections", json={"name": "Set-up: test", "environment": "test", "source": "synthetic"} | more)
    assert r.status_code == 201, r.text
    return r.json()


def test_the_steps_of_a_new_company(app, net, test_db_url):  # noqa: F811
    boss = person(app, "ana", "Blue")
    s = boss.get("/api/setup").json()
    assert s == {"canManage": True, "website": False, "slack": False, "people": 1, "telemetry": [], "full": False}
    boss.post("/api/monitoring/checks", json={"name": "Shop", "url": "https://shop.example.com/"})
    boss.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    c = connect(boss)
    dev = join(app, boss, "dev", "auditor")
    s = dev.get("/api/setup").json()
    assert (s["canManage"], s["website"], s["slack"], s["people"]) == (False, True, True, 2)  # everybody may see it
    assert [x["state"] for x in s["telemetry"]] == ["waiting"] and c["key"] not in dev.get("/api/setup").text and HOOK not in dev.get("/api/setup").text
    assert send(boss, c["key"], signals=("logs",)) == [200]
    t, = boss.get("/api/setup").json()["telemetry"]
    assert t["state"] == "learning" and t["signals"] == {"logs": True, "metrics": False, "traces": False} and t["services"] == ["payment"]
    assert send(boss, c["key"], service="cart") == [200] * 3
    t, = boss.get("/api/setup").json()["telemetry"]
    assert all(t["signals"].values()) and t["services"] == ["cart", "payment"] and t["refused"] == []
    send(boss, c["key"], environment="production")
    assert boss.get("/api/setup").json()["telemetry"][0]["refused"] == ["environment_mismatch"]
    with psycopg.connect(test_db_url) as db:
        db.execute("UPDATE telemetry_connections SET last_received_at = now() - interval '6 minutes' WHERE id=%s", (c["id"],))
    assert boss.get("/api/setup").json()["telemetry"][0]["state"] == "silent"
    boss.delete(f"/api/telemetry/connections/{c['id']}")
    assert boss.get("/api/setup").json()["telemetry"] == []


@pytest.mark.parametrize("said, shown", [("learning", "learning"), ("waiting", "learning"), ("ok", "on"), ("trouble", "on"), ("off", "off"), ("too much data", "too much data")])
def test_the_state_comes_from_the_detection(app, net, monkeypatch, said, shown):  # noqa: F811
    boss = person(app, "ana", "Blue")
    send(boss, connect(boss)["key"])
    monkeypatch.setattr(detection, "overview", lambda conn, org: [{"environment": "test", "source": "synthetic", "state": said}])
    assert boss.get("/api/setup").json()["telemetry"][0]["state"] == shown


def test_old_test_data_and_other_companies_do_not_count(app, net, monkeypatch):  # noqa: F811
    boss, other = person(app, "ana", "Blue"), person(app, "bob", "Red")
    connect(boss, source="historical")
    connect(other)
    assert boss.get("/api/setup").json()["telemetry"] == [] and len(other.get("/api/setup").json()["telemetry"]) == 1
    assert send(other, other.post("/api/telemetry/connections", json={"name": "Second", "environment": "b", "source": "live"}).json()["key"], environment="b") == [200] * 3
    monkeypatch.setenv("AEGIS_TELEMETRY_MAX_RECORDS", "1")
    assert other.get("/api/setup").json()["full"] is True and boss.get("/api/setup").json()["full"] is False
