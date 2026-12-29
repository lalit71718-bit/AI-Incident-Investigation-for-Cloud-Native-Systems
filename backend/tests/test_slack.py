"""The Connect Slack button. Slack is replaced; nothing leaves the computer."""
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import psycopg
import pytest
from test_live_checks import HOOK, net  # noqa: F401
from test_tenancy import app, join, person  # noqa: F401

from app import slack

TOKEN = "xoxb-" + "secret" * 5


@pytest.fixture()
def sl(app, net, monkeypatch):  # noqa: F811
    s = type("Slack", (), {"calls": [], "names": set(), "fail": {}, "scope": slack.SCOPES, "team": {"id": "T1", "name": "Blue Slack"}, "n": 0})()
    other = httpx.post

    def post(url, json=None, headers=None, timeout=None, data=None, auth=None):
        if not url.startswith(slack.API):
            return other(url, json=json, headers=headers, timeout=timeout)
        m = url[len(slack.API):]
        s.calls.append((m, json, data, auth, headers))
        if m in s.fail:
            v = s.fail[m]
            if isinstance(v, Exception):
                raise v
            return httpx.Response(200, json={"ok": False, "error": v})
        if m == "oauth.v2.access":
            return httpx.Response(200, json={"ok": True, "access_token": TOKEN, "scope": s.scope, "team": s.team, "authed_user": {"id": "U1"}})
        if m == "conversations.create":
            if json["name"] in s.names:
                return httpx.Response(200, json={"ok": False, "error": "name_taken"})
            s.names.add(json["name"])
            s.n += 1
            return httpx.Response(200, json={"ok": True, "channel": {"id": f"C{s.n}", "name": json["name"]}})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setenv("AEGIS_SLACK_CLIENT_ID", "1.2")
    monkeypatch.setenv("AEGIS_SLACK_CLIENT_SECRET", "client-secret")
    return s


def state(c):
    return parse_qs(urlsplit(c.post("/api/monitoring/slack/start").json()["url"]).query)["state"][0]


def connect(c, **kw):
    return c.post("/api/monitoring/slack/finish", json={"code": "abc", "state": state(c)} | kw)


def posts(s):
    return [j["channel"] for m, j, *_ in s.calls if m == "chat.postMessage"]


def alert(c):
    return c.post("/api/incidents", json={"title": "Slow", "alerts": "cart: slow", "severity": "critical"})


def test_one_click_makes_the_channel_and_alerts_arrive(app, net, sl, caplog, test_db_url):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    page = urlsplit(boss.post("/api/monitoring/slack/start").json()["url"])
    q = parse_qs(page.query)
    assert "team" not in q and page.netloc == "slack.com" and q["scope"] == ["channels:manage,chat:write"] and q["redirect_uri"] == ["https://aegis.example.com/slack/connected"]
    r = connect(boss)
    assert r.status_code == 200 and r.json() == {"channel": "aegis-alerts", "team": "Blue Slack", "link": "https://slack.com/app_redirect?channel=C1&team=T1"}
    assert [c[0] for c in sl.calls] == ["oauth.v2.access", "conversations.create", "conversations.invite", "chat.postMessage"]
    assert sl.calls[0][3] == ("1.2", "client-secret") and sl.calls[0][2]["redirect_uri"] == q["redirect_uri"][0] and sl.calls[2][1]["users"] == "U1"
    sl.calls.clear()
    alert(boss)
    (m, j, _, _, h), = sl.calls
    assert m == "chat.postMessage" and j["channel"] == "C1" and "Critical: Slow" in j["text"] and h["authorization"] == f"Bearer {TOKEN}"
    net.mails.clear()
    dev = join(app, boss, "dev", "developer")
    assert "app_redirect?channel=C1&amp;team=T1" in net.mails[0]["htmlContent"]
    seen = dev.get("/api/monitoring")
    assert seen.json()["alerts"]["slackGroup"]["link"].endswith("channel=C1&team=T1")
    with psycopg.connect(test_db_url) as c:
        stored = c.execute("select token from slack_connections").fetchone()[0]
    assert TOKEN not in stored + seen.text + r.text + caplog.text and "client-secret" not in seen.text + page.query


def test_two_companies_in_one_slack_get_their_own_channels(app, net, sl):  # noqa: F811
    one, two = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival & Co")
    assert connect(one).json()["channel"] == "aegis-alerts" and connect(two).json()["channel"] == "aegis-alerts-rival-co"
    sl.calls.clear()
    alert(two)
    assert posts(sl) == ["C2"]
    one.patch("/api/monitoring/alerts", json={"slackUrl": None})
    alert(one)
    alert(two)
    assert posts(sl) == ["C2", "C2"] and "auth.revoke" not in [c[0] for c in sl.calls]


def test_reconnecting_uses_the_same_channel(app, net, sl):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    connect(boss)
    boss.patch("/api/monitoring/alerts", json={"slackUrl": None})
    assert boss.get("/api/monitoring").json()["alerts"]["slack"] is False
    assert parse_qs(urlsplit(boss.post("/api/monitoring/slack/start").json()["url"]).query)["team"] == ["T1"]  # Slack then need not ask which one
    assert connect(boss).json()["channel"] == "aegis-alerts" and sl.n == 1
    sl.team = {"id": "T2", "name": "New Slack"}
    sl.names.clear()
    assert connect(boss).json()["link"].endswith("channel=C2&team=T2")


def test_button_and_pasted_address_never_send_twice(app, net, sl):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    boss.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    connect(boss)
    sl.calls.clear()
    alert(boss)
    assert posts(sl) == ["C1"] and not net.slack
    boss.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    alert(boss)
    assert posts(sl) == ["C1"] and len(net.slack) == 1


def test_the_answer_must_belong_to_the_same_person_and_company(app, net, sl, monkeypatch):  # noqa: F811
    boss, rival = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival")
    admin, sre = join(app, boss, "adm", "admin"), join(app, boss, "sam", "sre")
    mine = state(boss)
    org, user, until, sig = mine.split(".")
    for who, st in ((rival, mine), (admin, mine), (boss, "x"), (boss, mine[:-1] + ("0" if mine[-1] != "0" else "1")), (boss, f"{org}.{user}.{int(until) + 9999}.{sig}"), (boss, "é.é.é.é")):
        assert connect(who, state=st).status_code == 400
    assert sre.post("/api/monitoring/slack/start").status_code == 403 and connect(boss, code=5).status_code == 400
    assert sre.post("/api/monitoring/slack/finish", json={"code": "a", "state": mine}).status_code == 403
    now = time.time()
    monkeypatch.setattr(slack.time, "time", lambda: now + 1000)
    assert connect(boss, state=mine).status_code == 400
    assert not sl.calls


@pytest.mark.parametrize("fail,text", [({"oauth.v2.access": "invalid_code"}, "refused"), ({"conversations.create": "restricted_action"}, "does not let AEGIS"), ({"conversations.create": httpx.ConnectError("x")}, "could not be reached")])
def test_a_refusal_connects_nothing(app, net, sl, fail, text):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    sl.fail = fail
    r = connect(boss)
    assert r.status_code in (400, 409) and text in r.json()["error"] and boss.get("/api/monitoring").json()["alerts"]["slack"] is False


def test_missing_rights_connect_nothing(app, net, sl):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    sl.scope = "chat:write"
    assert connect(boss).status_code == 409 and [c[0] for c in sl.calls] == ["oauth.v2.access"]


def test_removed_in_slack_is_shown_and_emails_still_go(app, net, sl):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    connect(boss)
    sl.fail = {"chat.postMessage": "ratelimited"}
    assert boss.post("/api/monitoring/alerts/test").json()["results"][0]["ok"] is False
    assert boss.get("/api/monitoring").json()["alerts"]["slack"] is True  # only for the moment
    sl.fail = {"chat.postMessage": "account_inactive"}
    net.mails.clear()
    alert(boss)
    a = boss.get("/api/monitoring").json()["alerts"]
    assert a["slack"] is False and a["slackGroup"] is None and len(net.mails) == 1


def test_a_changed_secret_asks_to_connect_again(app, net, sl, monkeypatch):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    connect(boss)
    monkeypatch.setenv("AEGIS_SLACK_CLIENT_SECRET", "new")
    assert "Connect Slack again" in boss.post("/api/monitoring/alerts/test").json()["results"][0]["note"]
    monkeypatch.delenv("AEGIS_SLACK_CLIENT_SECRET")
    assert boss.get("/api/monitoring").json()["alerts"]["slackButton"] is False and boss.post("/api/monitoring/slack/start").status_code == 409


def test_secret_removed_while_connected_stops_nothing_else(app, net, sl, monkeypatch):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    connect(boss)
    monkeypatch.delenv("AEGIS_SLACK_CLIENT_SECRET")
    net.mails.clear()
    assert alert(boss).status_code == 200 and len(net.mails) == 1
    assert boss.post("/api/monitoring/alerts/test").json()["results"][0]["ok"] is False


JOIN = "https://join.slack.com/t/blue-slack/shared_invite/zt-1abc2def3-AbCdEf_gh~IJ"


def test_the_invite_link_is_for_members_only(app, net, sl):  # noqa: F811
    boss, other = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival & Co")
    save = lambda c, v: c.patch("/api/monitoring/alerts", json={"slackInvite": v}).status_code  # noqa: E731
    assert save(boss, JOIN) == 409  # no Slack yet
    connect(boss)
    for bad in ("https://evil.example.com/t/x/shared_invite/zt-1abc2def3", "javascript:alert(1)", JOIN + '"><b>', "http" + JOIN[5:], 5, ""):
        assert save(boss, bad) == 400, bad
    assert save(boss, JOIN) == 200
    net.mails.clear()
    dev = join(app, boss, "dev", "developer")
    assert JOIN in net.mails[0]["htmlContent"] and dev.get("/api/monitoring").json()["alerts"]["slackGroup"]["invite"] == JOIN
    assert save(dev, None) == 403 and JOIN not in other.get("/api/monitoring").text
    connect(boss)
    assert boss.get("/api/monitoring").json()["alerts"]["slackGroup"]["invite"] == JOIN  # the same Slack again
    sl.team = {"id": "T2", "name": "New Slack"}
    connect(boss)
    assert boss.get("/api/monitoring").json()["alerts"]["slackGroup"]["invite"] is None  # the link belongs to the old one
