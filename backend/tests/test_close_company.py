"""Closing a company stops everything, deletes nothing, and can be undone by an owner. Nothing leaves the computer (the fixture `net`)."""
import pytest
from test_changes import connect as github
from test_changes import deliver, message
from test_live_checks import mine, net, rounds  # noqa: F401
from test_telemetry import connect, fresh, log, send  # noqa: F401
from test_telemetry import body as records
from test_tenancy import app, incident, join, person  # noqa: F401

from app import alerts, detection, tenancy

URL = "https://shop.example.com/"


def add(c, url=URL):
    return c.post("/api/monitoring/checks", json={"name": "Shop", "url": url})


def orgs(c):
    return [o["name"] for o in c.get("/api/auth/me").json()["orgs"]]


def close(c, org=None):
    return c.post("/api/orgs/close", headers={"x-aegis-org": org} if org else {})


def reopen(c, org):
    return c.post("/api/orgs/reopen", json={"orgId": org})


@pytest.fixture()
def boss(app, net):  # noqa: F811
    return person(app, "ana", "FraudScope")


def test_only_an_owner_closes_and_opens(app, boss):  # noqa: F811
    admin, stranger = join(app, boss, "adm", "admin"), person(app, "eve", "Rival")
    assert close(admin).status_code == 403 and close(stranger, boss.org).status_code == 403 and orgs(boss) == ["FraudScope"]
    assert close(boss).status_code == 200
    assert orgs(boss) == orgs(admin) == [] and orgs(stranger) == ["Rival"]
    for c in (admin, stranger):
        assert c.get("/api/orgs/closed").json()["companies"] == [] and reopen(c, boss.org).status_code == 404
    assert [c["name"] for c in boss.get("/api/orgs/closed").json()["companies"]] == ["FraudScope"]
    assert reopen(boss, boss.org).status_code == 200 and orgs(boss) == orgs(admin) == ["FraudScope"]
    assert reopen(boss, boss.org).status_code == 404  # it is open
    assert reopen(boss, "x").status_code == 404


def test_nothing_can_be_read_or_changed_while_closed_and_the_history_comes_back(boss):
    iid = incident(boss)
    assert close(boss).status_code == 200
    here = {"x-aegis-org": boss.org}
    assert boss.get("/api/investigate", headers=here).status_code == boss.patch("/api/orgs/current", json={"name": "New"}, headers=here).status_code == 403
    assert boss.post("/api/orgs/switch", json={"orgId": boss.org}).status_code == 403 and close(boss, boss.org).status_code == 403
    reopen(boss, boss.org)
    assert [i["id"] for i in mine(boss)] == [iid]
    assert boss.get("/api/auth/me").json()["org"]["id"] == boss.org


def test_checks_and_alerts_stop_and_start_again(boss, net):  # noqa: F811
    add(boss)
    net.site = 500
    rounds(2)
    close(boss)
    rounds(4)
    alerts.send(boss.org, "live-x", "late", [])
    assert not net.mails and not net.slack
    reopen(boss, boss.org)
    rounds(3)
    assert len(net.mails) == 1 and len(mine(boss)) == 1


def test_keys_github_and_invitations_stop_and_start_again(app, boss):  # noqa: F811
    key, hook = connect(boss)["key"], github(boss)
    token = boss.post("/api/orgs/invitations", json={"email": "sam@example.com", "role": "sre"}).json()["token"]
    sam = person(app, "sam")
    assert send(boss, key, "logs", records("logs", log())).status_code == 200 and detection.known(boss.org, "staging", "synthetic")
    close(boss)
    assert not detection.known(boss.org, "staging", "synthetic")
    assert send(boss, key, "logs", records("logs", log("two"))).status_code == 401
    assert deliver(app, hook, message()).status_code == 403
    assert sam.post("/api/invitations/preview", json={"token": token}).status_code == sam.post("/api/invitations/accept", json={"token": token}).status_code == 404
    reopen(boss, boss.org)
    assert send(boss, key, "logs", records("logs", log("three"))).status_code == 200
    assert deliver(app, hook, message()).json() == {"stored": True}
    assert sam.post("/api/invitations/accept", json={"token": token}).status_code == 200


def test_name_and_website_are_free_meanwhile(app, boss):  # noqa: F811
    add(boss)
    add(boss, "https://api.example.com/")
    close(boss)
    new = boss.post("/api/orgs", json={"name": "FraudScope", "website": URL})
    assert new.status_code == 201
    r = reopen(boss, boss.org)
    assert r.status_code == 409 and "Rename or close" in r.json()["error"]
    boss.patch("/api/orgs/current", json={"name": "FraudScope new"}, headers={"x-aegis-org": new.json()["org"]["id"]})
    r = reopen(boss, boss.org)
    assert r.status_code == 200 and r.json()["websitesLost"] == [URL]  # the newer company keeps it
    assert [c["url"] for c in boss.get("/api/monitoring", headers={"x-aegis-org": boss.org}).json()["checks"]] == ["https://api.example.com/"]


def test_the_first_workspace_stays_open(app, boss, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "0")
    r = close(boss, tenancy.ORIGINAL_ORG)
    assert r.status_code == 409 and "first workspace" in r.json()["error"]
