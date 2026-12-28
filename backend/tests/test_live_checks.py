"""Live checks and alerts. The network is replaced; nothing leaves the computer."""
import asyncio
import json
from datetime import datetime, timezone

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from test_tenancy import app, incident, join, person  # noqa: F401  (app is a fixture)

from app import alerts, live_checks, mail

HOOK = "https://hooks.slack.com/services/" + "T0000/B0000/" + "x" * 24
SITE = "https://shop.example.com/health"


@pytest.fixture()
def net(app, monkeypatch, test_db_url):  # noqa: F811
    """What was sent, and what the checked address answers (a status, or an exception)."""
    with psycopg.connect(test_db_url) as db:  # the tests share one database and one address, and an address belongs to one company
        db.execute("UPDATE alert_settings SET slack_url=NULL")
    n = type("Net", (), {"mails": [], "slack": [], "site": 200, "control": 200, "slack_status": 200})()

    def post(url, json=None, headers=None, timeout=None):
        if "slack" in url:
            n.slack.append((url, json))
            return httpx.Response(n.slack_status)
        n.mails.append(json)
        return httpx.Response(201)

    async def open_address(url):
        v = n.control if url == live_checks.CONTROL else n.site
        if isinstance(v, BaseException):
            raise v
        return v

    async def public_ip(host):
        return "93.184.215.14"

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(live_checks, "open_address", open_address)
    monkeypatch.setattr(live_checks, "public_ip", public_ip)
    monkeypatch.setattr(alerts, "later", lambda fn, *a: fn(*a))
    for k, v in {"AEGIS_MAIL_KEY": "test-key", "AEGIS_MAIL_FROM": "aegis@example.com", "AEGIS_WEB_URL": "https://aegis.example.com"}.items():
        monkeypatch.setenv(k, v)
    with psycopg.connect(test_db_url) as c:
        c.execute("delete from live_checks")
    live_checks._checks.clear()
    live_checks.changed()
    return n


def rounds(n):
    async def go():
        for _ in range(n):
            await live_checks.run_once()

    asyncio.run(go())


def setup(app):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    assert boss.post("/api/monitoring/checks", json={"name": "Payment page", "url": SITE}).status_code == 201
    return boss


def mine(c):
    return [i for i in c.get("/api/investigate").json()["incidents"] if i["source"] == "submitted"]


def test_a_broken_site_opens_one_incident_tells_people_and_recovers(app, net):  # noqa: F811
    boss = setup(app)
    boss.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    rounds(1)
    net.site = 503
    rounds(2)
    assert not mine(boss) and not net.mails  # two failures are not enough
    rounds(5)
    inc, = mine(boss)
    assert inc["title"] == "Payment page does not answer: HTTP 503" and inc["severity"] == "critical" and inc["ack"] is None
    m, = net.mails
    assert m["to"] == [{"email": "ana@example.com"}] and "Blue Bakery" in m["subject"]
    assert f"https://aegis.example.com/workbench?incident={inc['id']}" in m["htmlContent"]
    (url, s), = net.slack
    assert url == HOOK and "HTTP 503" in json.dumps(s) and inc["id"] in json.dumps(s)
    seen = boss.get("/api/monitoring").json()["checks"][0]
    assert (seen["state"], seen["incidentId"], seen["last"]["said"]) == ("down", inc["id"], "HTTP 503")
    log = boss.get(f"/api/decisions?incidentId={inc['id']}").json()["entries"]
    assert {"incident_submitted", "investigation_run"} <= {e["action"] for e in log}  # the first look is ready
    base = f"/api/incidents/{inc['id']}/runs"
    run, = boss.get(base).json()["runs"]
    shown = boss.get(f"{base}/{run['id']}").json()
    assert run["mode"] == "offline-heuristic" and any("HTTP 503" in t["text"] for t in shown["telemetry"]) and shown["run"]["hypotheses"]
    assert "Gemini" not in json.dumps(shown)
    net.site = 200
    rounds(1)
    assert len(net.mails) == 1
    rounds(3)
    assert len(net.mails) == len(net.slack) == 2 and "Working again" in net.mails[1]["subject"]
    assert boss.get("/api/monitoring").json()["checks"][0]["state"] == "up"


def test_up_and_down_within_an_hour_stays_one_quiet_incident(app, net, test_db_url):  # noqa: F811
    boss = setup(app)
    for _ in range(3):
        net.site = httpx.ConnectError("x")
        rounds(3)
        net.site = 200
        rounds(2)
    assert len(mine(boss)) == 1 and len(net.mails) == 2
    with psycopg.connect(test_db_url) as c:
        c.execute("update live_checks set opened_at=now() - interval '2 hours'")
    net.site = 500
    rounds(3)
    assert len(mine(boss)) == 2 and len(net.mails) == 3


def test_a_fault_of_our_own_connection_alarms_nobody(app, net):  # noqa: F811
    boss = setup(app)
    net.site = net.control = httpx.ConnectError("x")
    rounds(4)
    assert not mine(boss) and not net.mails
    net.control = 200
    rounds(1)
    assert len(mine(boss)) == 1


def test_state_survives_a_restart_and_two_servers_open_one_incident(app, net):  # noqa: F811
    boss = setup(app)
    net.site = 500
    rounds(3)
    live_checks._checks.clear()
    live_checks.changed()
    rounds(4)
    assert len(mine(boss)) == 1 and len(net.mails) == 1
    c, = live_checks._checks.values()
    c.down = False  # as a second server that does not know it yet
    rounds(1)
    assert len(mine(boss)) == 1 and len(net.mails) == 1
    net.site = 200
    rounds(2)
    assert "Working again" in net.mails[1]["subject"]


def test_who_gets_alerts(app, net):  # noqa: F811
    boss = setup(app)
    sre, dev = join(app, boss, "sam", "sre"), join(app, boss, "dev", "developer")
    net.mails.clear()
    to = lambda: sorted(m["to"][0]["email"] for m in net.mails)  # noqa: E731
    post = lambda severity: boss.post("/api/incidents", json={"title": "Slow", "alerts": "cart: slow", "severity": severity})  # noqa: E731
    post("low")
    post(None)
    assert not net.mails
    post("high")
    assert to() == ["ana@example.com", "dev@example.com", "sam@example.com"]  # every member
    net.mails.clear()
    assert sre.patch("/api/monitoring/me", json={"muted": True}).status_code == 200
    assert sre.get("/api/monitoring").json()["alerts"]["muted"] is True and boss.get("/api/monitoring").json()["alerts"]["muted"] is False
    post("critical")
    assert to() == ["ana@example.com", "dev@example.com"]
    net.mails.clear()
    boss.patch("/api/monitoring/alerts", json={"email": False})
    post("critical")
    assert not net.mails
    assert dev.get("/api/monitoring").json()["alerts"]["youGetThem"] is True


def test_slack_address_is_checked_and_never_shown_or_logged(app, net, caplog, test_db_url):  # noqa: F811
    boss = person(app, "ana", "Blue <!channel> & Co")
    for bad in ("https://evil.example/services/T/B/x", "http://hooks.slack.com/services/T/B/x", HOOK + "/../x", HOOK + "@evil.example", "https://hooks.slack.com.evil.example/services/T/B/x", 5, {"a": 1}, ""):
        assert boss.patch("/api/monitoring/alerts", json={"slackUrl": bad}).status_code == 400, bad
    assert boss.patch("/api/monitoring/alerts", json={}).status_code == 400 and boss.patch("/api/monitoring/alerts", json={"email": "no"}).status_code == 400
    r = boss.patch("/api/monitoring/alerts", json={"slackUrl": f" {HOOK} "})
    page = boss.get("/api/monitoring").text
    assert r.status_code == 200 and '"slack":true' in page and HOOK not in page + r.text and "x" * 24 not in page
    t = boss.post("/api/monitoring/alerts/test").json()["results"]
    assert [x["ok"] for x in t] == [True, True] and "<!channel>" not in json.dumps(net.slack) and "&lt;!channel&gt; &amp; Co" in json.dumps(net.slack)
    net.slack_status = 404
    assert boss.post("/api/monitoring/alerts/test").json()["results"][0]["ok"] is False
    with psycopg.connect(test_db_url) as c:
        assert not c.execute("select 1 from audit_log where detail like '%%hooks.slack%%'").fetchone()
    assert "slack message refused with status 404" in caplog.text and "x" * 24 not in caplog.text
    boss.patch("/api/monitoring/alerts", json={"slackUrl": None})
    assert boss.get("/api/monitoring").json()["alerts"]["slack"] is False


def test_every_company_has_its_own_slack_group(app, net):  # noqa: F811
    one, two, none = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival"), person(app, "cat", "No Slack")
    other = HOOK.replace("T0000", "T1111")
    one.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    two.patch("/api/monitoring/alerts", json={"slackUrl": other})
    seen = lambda: [(u, "Blue Bakery" in json.dumps(m), "Rival" in json.dumps(m)) for u, m in net.slack]  # noqa: E731
    for boss in (one, two, none):
        boss.post("/api/incidents", json={"title": "Slow", "alerts": "cart: slow", "severity": "critical"})
    assert seen() == [(HOOK, True, False), (other, False, True)]
    net.slack.clear()
    two.patch("/api/monitoring/alerts", json={"slackUrl": None})
    for boss in (one, two):
        boss.post("/api/monitoring/alerts/test")
    assert seen() == [(HOOK, True, False)]
    assert join(app, one, "dev", "developer").patch("/api/monitoring/alerts", json={"slackUrl": other}).status_code == 403


def test_a_test_alert_goes_only_to_who_asks(app, net):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    join(app, boss, "sam", "sre")
    net.mails.clear()
    boss.post("/api/monitoring/alerts/test")
    assert [m["to"][0]["email"] for m in net.mails] == ["ana@example.com"]
    assert [boss.post("/api/monitoring/alerts/test").status_code for _ in range(5)][-1] == 429


def test_on_it(app, net):  # noqa: F811
    boss, rival = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival")
    sre, auditor = join(app, boss, "sam", "sre"), join(app, boss, "aud", "auditor")
    boss.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    iid = incident(boss)
    net.mails.clear()
    url = f"/api/incidents/{iid}/ack"
    assert rival.post(url).status_code == 404 and auditor.post(url).status_code == 403
    assert boss.post("/api/incidents/inc-checkout-latency/ack").status_code == 404  # a sample
    a, b = sre.post(url).json(), boss.post(url).json()
    assert a["new"] is True and b["new"] is False and a["ack"]["by"] == b["ack"]["by"] == "sam@example.com"
    assert mine(boss)[0]["ack"]["by"] == "sam@example.com" and "sam@example.com is on it" in json.dumps(net.slack[0]) and len(net.slack) == 1 and not net.mails


def test_companies_and_roles(app, net):  # noqa: F811
    boss, rival = setup(app), person(app, "ben", "Rival")
    sre = join(app, boss, "sam", "sre")
    cid = boss.get("/api/monitoring").json()["checks"][0]["id"]
    assert rival.get("/api/monitoring").json()["checks"] == [] and rival.delete(f"/api/monitoring/checks/{cid}").status_code == 404
    assert len(sre.get("/api/monitoring").json()["checks"]) == 1
    for r in (sre.post("/api/monitoring/checks", json={"name": "Mine", "url": SITE}), sre.delete(f"/api/monitoring/checks/{cid}"), sre.patch("/api/monitoring/alerts", json={"email": False}), sre.post("/api/monitoring/alerts/test")):
        assert r.status_code == 403
    assert boss.post("/api/monitoring/checks", json={"name": "Again", "url": SITE}).status_code == 409
    for n in range(4):
        assert boss.post("/api/monitoring/checks", json={"name": f"Page {n}", "url": f"{SITE}{n}"}).status_code == 201
    assert boss.post("/api/monitoring/checks", json={"name": "Sixth", "url": SITE + "x"}).status_code == 409
    assert boss.delete(f"/api/monitoring/checks/{cid}").status_code == 200
    net.site = 500
    rounds(3)
    assert len(mine(boss)) == 4 and not mine(rival)


@pytest.mark.parametrize("bad", ["", None, 5, ["https://a.example"], "shop.example.com", "ftp://a.example/", "file:///etc/passwd", "https://localhost/", "https://user:pw@a.example/", "https://a.example/?key=1", "https://a.example/?", "https://a.example/#x",
                                 "https://a.example:8080/", "https://a.example:99999/", "https://[::1]/", "https://a.example/a b", "https://a.example/\r\nHost: x", "https://" + "a" * 400 + ".example/"])
def test_addresses_that_are_refused(bad):
    with pytest.raises(live_checks.Refused):
        live_checks.clean_url(bad)


@pytest.mark.parametrize("ips,fine", [(["93.184.215.14"], True), (["127.0.0.1"], False), (["10.1.2.3"], False), (["169.254.169.254"], False), (["192.168.0.1"], False), (["100.64.0.1"], False), (["0.0.0.0"], False), (["224.0.0.1"], False), (["93.184.215.14", "10.0.0.1"], False)])
def test_only_public_addresses_are_opened(monkeypatch, ips, fine):
    async def go():
        async def lookup(*_, **__):
            return [(2, 1, 6, "", (ip, 0)) for ip in ips]

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup, raising=False)
        return await live_checks.public_ip("a.example")

    if fine:
        assert asyncio.run(go()) == ips[0]
    else:
        with pytest.raises(live_checks.Refused):
            asyncio.run(go())


def test_the_connection_goes_to_the_checked_address_and_follows_no_redirect(monkeypatch):
    seen = []

    async def public_ip(host):
        return "93.184.215.14"

    def answer(request):
        seen.append(request)
        return httpx.Response(302, headers={"location": "http://127.0.0.1/"})

    real = httpx.AsyncClient
    monkeypatch.setattr(live_checks, "public_ip", public_ip)
    monkeypatch.setattr(live_checks.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(answer), **k))
    r = asyncio.run(live_checks.probe("https://a.example/health"))
    q, = seen
    assert q.url.host == "93.184.215.14" and q.headers["host"] == "a.example" and q.extensions["sni_hostname"] == "a.example"
    assert r.ok and r.said == "HTTP 302" and r.at <= datetime.now(timezone.utc)


def test_without_settings_nothing_is_sent(app, net, monkeypatch):  # noqa: F811
    monkeypatch.delenv("AEGIS_MAIL_KEY")
    boss = setup(app)
    net.site = 500
    rounds(3)
    assert len(mine(boss)) == 1 and not net.mails and not mail.enabled()
    assert TestClient(app).get("/api/monitoring").status_code == 401


def test_every_company_needs_its_own_slack_group(app, net):  # noqa: F811
    one, two = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival & Co")
    assert one.patch("/api/monitoring/alerts", json={"slackUrl": HOOK}).status_code == 200
    r = two.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    assert r.status_code == 409 and "its own" in r.text and "Blue Bakery" not in r.text
    assert two.get("/api/monitoring").json()["alerts"]["slack"] is False
    assert one.patch("/api/monitoring/alerts", json={"slackUrl": HOOK}).status_code == 200  # the same company may save it again


def test_a_second_company_of_one_person_starts_from_the_beginning(app, net):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    boss.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    boss.post("/api/monitoring/checks", json={"name": "Shop", "url": "https://shop.example.com/"})
    old = boss.get("/api/setup").json()
    assert old["website"] and old["slack"]
    assert boss.post("/api/orgs", json={"name": "Second Shop"}).status_code in (200, 201)
    assert boss.get("/api/setup").json() == {"canManage": True, "website": False, "slack": False, "people": 1, "telemetry": [], "full": False}
