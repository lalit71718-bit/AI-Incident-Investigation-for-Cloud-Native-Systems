"""Automatic detection, over the real intake tables. The clock is chosen by the test; messages are caught."""
from datetime import timedelta

import psycopg
import pytest
from telemetry_data import log, metric, moment, put, span
from test_tenancy import app, join, person  # noqa: F401

from app import alerts, detection
from app.intelligence import retrieval, scope

BUILD = scope.build

NAMES = {"web": "zebra-front", "calls": "quokka-orders", "below": "mango-rates"}  # invented on purpose: no name may be special


@pytest.fixture()
def shop(app, monkeypatch, test_db_url, request):  # noqa: F811
    s = type("Shop", (), {})()
    s.sent, s.url, s.at = [], test_db_url, moment(90)
    monkeypatch.setattr(alerts, "later", lambda fn, *a: fn(*a))
    monkeypatch.setattr(alerts, "send", lambda org, iid, head, lines, emails=True, ask=None: s.sent.append((head, lines, emails)))
    s.source = getattr(request, "param", "live")
    detection.forget()
    s.boss = person(app, "ana", "Blue Bakery")
    c = s.boss.post("/api/telemetry/connections", json={"name": "shop", "environment": "staging", "source": s.source}).json()
    s.connection = c["connection"]["id"] if "connection" in c else c["id"]
    s.n = 0

    def traffic(start, stop, every=6, bad=None, slow=None, skip=()):
        """Requests web -> calls -> below, from `start` to `stop` minutes after s.at."""
        rows, t = [], start * 60.0
        while t < stop * 60:
            s.n += 1
            ts, n = s.at + timedelta(seconds=t), s.n
            fails, ms = bad == "all" or bool(bad) and n % bad == 0, 900 if slow else 20
            code = 500 if fails else 200
            chain = [(NAMES["web"], 1, None), (NAMES["calls"], 2, 1), (NAMES["below"], 3, 2)]
            for i, (name, sid, parent) in enumerate(chain):
                if name not in skip:
                    rows.append(span(name, ts + timedelta(milliseconds=i), n, n * 10 + sid, n * 10 + parent if parent else None, ms=ms + 9 - 3 * i, code=code, status="error" if fails else "unset") | {"received_at": ts})
            t += every
        put(s.url, s.boss.org, s.connection, rows, source=s.source)

    def look(minute, seen=True):
        at = s.at + timedelta(minutes=minute)
        if seen:
            with detection._lock:
                k = (s.boss.org, "staging", s.source)
                detection._streams.setdefault(k, detection.Stream(*k, at)).seen = at
        for place in (retrieval, scope):  # an investigation of that moment, not of today
            monkeypatch.setattr(place, "build", lambda org, sc, now: BUILD(org, sc, at))
        detection.round_once(at)
        return state(s)

    s.traffic, s.look = traffic, look
    return s


def state(s):
    return detection.known(s.boss.org, "staging", s.source)


def incidents(s):
    return [i for i in s.boss.get("/api/investigate").json()["incidents"] if i["source"] == "submitted"]


def test_a_healthy_hour_opens_nothing(shop):
    shop.traffic(-40, 12)
    for m in range(0, 12):
        assert shop.look(m).said == "ok"
    assert incidents(shop) == [] and shop.sent == []


def test_failures_open_one_incident_name_the_service_and_close_it(shop):
    shop.traffic(-40, 0)
    shop.traffic(0, 4, bad=2)
    shop.traffic(4, 16)
    assert shop.look(0).said == "ok"
    assert shop.look(1).said == "suspicious" and incidents(shop) == []  # one look is not enough
    assert shop.look(2).said == "trouble"
    (i,) = incidents(shop)
    assert i["title"] == f"{NAMES['below']}: requests fail (2 more affected)" and i["severity"] in ("high", "critical") and i["scope"]["end"] is None
    head, lines, emails = shop.sent[0]
    assert head == f"URGENT: Server errors in {NAMES['below']}" and emails and lines[0] == "Environment: staging"
    assert any(x.startswith(f"Suspected cause: {NAMES['below']} (errors)") for x in lines)
    for m in range(3, 9):
        assert shop.look(m).said == "trouble"
    assert len(shop.sent) == 1  # callers that fail as well are no second alarm
    done = [m for m in range(9, 14) if shop.look(m).said == "ok"]
    assert done and shop.sent[-1][0] == "Working again" and len(shop.sent) == 2
    (i,) = incidents(shop)
    assert i["scope"]["end"] and len(shop.boss.get(f"/api/incidents/{i['id']}/runs").json()["runs"]) == 2
    actions = [e["action"] for e in shop.boss.get("/api/audit/export", params={"incidentId": i["id"]}).json()["entries"]]
    assert "incident_submitted" in actions and "detection_ended" in actions


def test_a_long_fault_does_not_become_normal(shop):
    shop.traffic(-40, 0)
    shop.traffic(0, 61, slow=True)
    for m in range(1, 60, 3):
        shop.look(m)
    assert shop.look(60).said == "trouble" and len(incidents(shop)) == 1 and len(shop.sent) == 1


def test_a_service_that_stops_sending(shop):
    shop.traffic(-40, 0, every=5)
    shop.traffic(0, 20, every=5, skip=(NAMES["below"],))
    for m in range(1, 8):
        shop.look(m)
    assert f"{NAMES['below']}|silent" in state(shop).signs and len(incidents(shop)) == 1
    assert shop.look(9).said == "trouble"


def test_everything_stops_is_one_incident_and_watching_ends_after_an_hour(shop):
    shop.traffic(-40, 0, every=5)
    shop.look(0)
    for m in range(1, 8):
        shop.look(m, seen=False)
    (i,) = incidents(shop)
    assert "stopped sending data" in i["title"] and "Nothing arrives from this environment at all" in i["alerts"][0]
    shop.look(62, seen=False)
    assert state(shop) is None and incidents(shop)[0]["scope"]["end"]


def test_silence_after_a_refused_request_is_not_a_fault(shop):
    shop.traffic(-40, 0, every=5)
    shop.look(0)
    state(shop).refused = shop.at
    for m in range(1, 8):
        shop.look(m)
    assert incidents(shop) == []


def test_a_new_company_is_not_alarmed_by_a_few_failures(shop):
    shop.traffic(-4, 3, bad=10)
    for m in range(0, 3):
        shop.look(m)
    assert incidents(shop) == [] and state(shop).said == "learning"


def test_trouble_that_was_always_there_is_no_news(shop):
    shop.traffic(-40, 8, bad=5)
    for m in range(0, 8):
        shop.look(m)
    assert incidents(shop) == []


def test_full_memory_and_a_crash_in_the_log(shop):
    shop.traffic(-40, 6)
    t = lambda m: shop.at + timedelta(minutes=m)
    put(shop.url, shop.boss.org, shop.connection, [metric(NAMES["web"], t(m / 2), "process_memory_utilization_ratio", 0.97 if m >= 0 else 0.4) for m in range(-80, 12)] + [log(NAMES["calls"], t(0.5), "fatal error: out of memory", "CRITICAL")], source="live")
    for m in range(1, 4):
        shop.look(m)
    assert {f"{NAMES['web']}|memory", f"{NAMES['calls']}|crash"} <= state(shop).signs and len(incidents(shop)) == 1


def test_the_same_trouble_again_uses_the_same_incident(shop):
    shop.traffic(-40, 0)
    shop.traffic(0, 3, bad=2)
    shop.traffic(3, 14)
    shop.traffic(14, 20, bad=2)
    for m in range(0, 19):
        shop.look(m)
    assert len(incidents(shop)) == 1 and incidents(shop)[0]["scope"]["end"] is None
    assert [h for h, _, _ in shop.sent][1:] == ["Working again", "The trouble is back"] and shop.sent[-1][2] is False


def test_a_restarted_server_goes_on_with_the_open_incident(shop):
    shop.traffic(-40, 0)
    shop.traffic(0, 8, bad=2)
    for m in range(1, 4):
        shop.look(m)
    detection.forget()
    for m in range(4, 7):
        assert shop.look(m).said == "trouble"
    assert len(incidents(shop)) == 1 and len(shop.sent) == 1


def test_switching_off_and_who_may(app, shop):  # noqa: F811
    shop.traffic(-40, 0)
    shop.traffic(0, 8, bad=2)
    dev, other = join(app, shop.boss, "dev", "developer"), person(app, "eve", "Red Bakery")
    off = {"environment": "staging", "source": "live", "watch": False}
    assert dev.patch("/api/monitoring/detection", json=off).status_code == 403
    assert other.patch("/api/monitoring/detection", json=off).status_code == 404
    assert other.get("/api/monitoring").json()["detection"] == []
    for m in range(1, 3):
        shop.look(m)
    assert shop.boss.get("/api/monitoring").json()["detection"][0]["state"] == "trouble"
    assert shop.boss.patch("/api/monitoring/detection", json=off).status_code == 200
    assert incidents(shop)[0]["scope"]["end"]
    for m in range(3, 6):
        assert shop.look(m).said == "off"
    assert len(incidents(shop)) == 1 and shop.boss.get("/api/monitoring").json()["detection"][0]["state"] == "off"


def test_the_intake_starts_the_watching(app, shop):  # noqa: F811
    c = shop.boss.post("/api/telemetry/connections", json={"name": "second", "environment": "prod", "source": "live"}).json()
    old = shop.boss.post("/api/telemetry/connections", json={"name": "third", "environment": "past", "source": "historical"}).json()
    from fastapi.testclient import TestClient

    sender = TestClient(app)
    for k in (c["key"], old["key"]):
        assert sender.post("/api/otlp/v1/logs", json={"resourceLogs": []}, headers={"authorization": f"Bearer {k}"}).status_code == 200
    assert sender.post("/api/otlp/v1/logs", json={"resourceLogs": []}, headers={"authorization": "Bearer wrong"}).status_code == 401
    assert [k[1] for k in detection._streams] == ["prod"]


def test_a_database_error_keeps_the_saved_state(shop, monkeypatch):
    shop.traffic(-40, 0)
    shop.traffic(0, 8, bad=2)
    shop.look(1)
    good = detection.repo.save_incident
    monkeypatch.setattr(detection.repo, "save_incident", lambda *a, **k: (_ for _ in ()).throw(psycopg.OperationalError("x")))
    shop.look(2)
    assert incidents(shop) == [] and shop.sent == []
    monkeypatch.setattr(detection.repo, "save_incident", good)
    shop.look(3)
    assert len(incidents(shop)) == 1 and len(shop.sent) == 1


# ---------- one trouble is one incident: alerts of the company's own tool ----------

@pytest.fixture()
def tool(app, shop, monkeypatch):  # noqa: F811
    """`alert` sends what an alerting tool sends, with the key of the connection."""
    key = shop.boss.post("/api/telemetry/connections", json={"name": "alerts", "environment": "staging", "source": shop.source}).json()["key"]
    monkeypatch.delenv("AEGIS_WEBHOOK_TOKEN", raising=False)

    def alert(minute, severity="critical", name="Customers cannot order"):
        at = shop.at + timedelta(minutes=minute)
        labels = {"alertname": name, "service": NAMES["web"], "severity": severity}
        r = shop.boss.post("/api/webhooks/alertmanager", json={"groupKey": name, "commonLabels": labels, "alerts": [{"status": "firing", "labels": labels, "startsAt": at.isoformat()}]}, headers={"authorization": f"Bearer {key}"}).json()
        with psycopg.connect(shop.url) as c:  # the clock of the test, not of today
            c.execute("UPDATE incidents SET created_at=%s, started_at=%s WHERE id=%s AND id LIKE 'am-%%'", (at, at, r["incidentId"]))
        return r

    shop.alert = alert
    return shop


def actions(s, iid):
    with psycopg.connect(s.url) as c:
        return [r[0] for r in c.execute("SELECT action FROM audit_log WHERE incident_id=%s", (iid,)).fetchall()]


def test_the_detection_goes_on_with_the_incident_of_an_alert(tool):
    tool.traffic(-40, 0)
    tool.traffic(0, 6, bad=2)
    tool.look(0)
    first = tool.alert(1)
    assert first["created"]
    tool.look(2)
    s = tool.look(3)
    only, = incidents(tool)
    assert s.incident == only["id"] == first["incidentId"] and "detection_joined" in actions(tool, only["id"])
    assert len(tool.boss.get(f"/api/incidents/{only['id']}/runs").json()["runs"]) == 1  # investigated by itself
    head, lines, _ = tool.sent[-1]
    assert head.startswith('More about "Customers cannot order') and NAMES["below"] in head and any(x.startswith("Suspected cause") for x in lines) and not any("Nobody" in x for x in lines)
    tool.traffic(6, 20)
    for m in range(4, 20):
        tool.look(m)
    assert len(incidents(tool)) == 1 and incidents(tool)[0]["scope"]["end"]  # and it ends it


def test_an_alert_joins_the_incident_of_the_detection(tool):
    tool.traffic(-40, 0)
    tool.traffic(0, 6, bad=2)
    for m in (0, 1, 2):
        tool.look(m)
    only, = incidents(tool)
    n = len(tool.sent)
    for _ in range(2):  # tools send again
        r = tool.alert(2)
        assert not r["created"] and r["incidentId"] == only["id"]
    assert len(incidents(tool)) == 1 and actions(tool, only["id"]).count("alert_joined") == 1 and len(tool.sent) == n  # people know already


def test_an_old_alert_or_one_of_another_environment_is_another_trouble(tool):
    tool.traffic(-40, 0)
    tool.traffic(0, 6, bad=2)
    tool.alert(-30)
    for m in (0, 1, 2):
        tool.look(m)
    assert sorted(i["id"][:3] for i in incidents(tool)) == ["am-", "aut"]


def test_a_decision_of_a_person_is_not_made_invalid(tool):
    """An approval belongs to one investigation. The detection must not start a newer one behind the person's back."""
    tool.traffic(-40, 0)
    tool.traffic(0, 6, bad=2)
    for m in (0, 1, 2):
        tool.look(m)
    only, = incidents(tool)
    runs = lambda: tool.boss.get(f"/api/incidents/{only['id']}/runs").json()["runs"]  # noqa: E731
    r = tool.boss.post("/api/decisions", json={"incidentId": only["id"], "action": "confirm", "hypothesisIndex": 0, "investigationId": runs()[0]["id"]})
    assert r.status_code == 200, r.text
    tool.traffic(6, 20)
    for m in range(3, 20):
        tool.look(m)
    assert len(runs()) == 1 and incidents(tool)[0]["scope"]["end"] and tool.sent[-1][0] == "Working again"


@pytest.mark.parametrize("shop", ["historical"], indirect=True)
def test_an_alert_for_historical_data_is_a_normal_incident(tool):
    assert tool.alert(1)["created"] and len(incidents(tool)) == 1  # the detection never watches such data
