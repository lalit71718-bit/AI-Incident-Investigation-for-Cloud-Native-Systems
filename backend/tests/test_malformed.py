"""Malformed input at every address that reads JSON, and in the address line: always a clear refusal, never a server error. Real PostgreSQL."""
import json
import re

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import body, config, guard

PW, HOOK = "correct horse battery", "/api/webhooks/alertmanager"
NOBODY = "00000000-0000-0000-0000-000000000009"
ADDRESSES = [("POST", "/api/auth/signup"), ("POST", "/api/auth/login"), ("POST", "/api/orgs"), ("POST", "/api/orgs/switch"), ("POST", "/api/orgs/reopen"), ("PATCH", "/api/orgs/current"), ("PATCH", f"/api/orgs/members/{NOBODY}"),
             ("POST", "/api/orgs/invitations"), ("POST", "/api/invitations/preview"), ("POST", "/api/invitations/accept"), ("POST", "/api/incidents"), ("POST", "/api/investigate"),
             ("POST", "/api/decisions"), ("POST", "/api/recovery"), ("POST", "/api/monitoring/checks"), ("PATCH", "/api/monitoring/alerts"), ("PATCH", "/api/monitoring/me"), ("PATCH", "/api/monitoring/detection"), ("POST", "/api/monitoring/rehearsal"), ("POST", "/api/monitoring/slack/finish"), ("POST", "/api/telemetry/connections"), ("POST", "/api/incidents/INCIDENT/related/OTHER"),
             ("POST", "/api/incidents/INCIDENT/remediation"), ("POST", f"/api/incidents/INCIDENT/remediation/{NOBODY}/decision"), ("POST", f"/api/incidents/INCIDENT/remediation/{NOBODY}/execute"), ("POST", HOOK)]
LINES = "10:02:14 [log] cart: ERROR timeout\n10:02:15 [span] cart: Call = 2900"


@pytest.fixture(scope="module")
def c(test_db_url, tmp_path_factory):
    with pytest.MonkeyPatch.context() as m:
        m.setattr(config, "DATABASE_URL", test_db_url)
        m.setenv("AEGIS_REQUIRE_AUTH", "1")
        m.setenv("AEGIS_WEBHOOK_TOKEN", "hook-test-token")
        for name in ("AEGIS_PUBLIC", "GEMINI_API_KEY"):
            m.delenv(name, raising=False)
        from app import main

        m.setattr(main, "DATA_DIR", tmp_path_factory.mktemp("data"))
        guard.limiter.reset()
        with TestClient(main.app, raise_server_exceptions=False) as client:  # an unexpected error becomes the 500 that a visitor would see
            assert client.post("/api/auth/signup", json={"email": "ana@example.com", "password": PW, "name": "Ana"}).status_code == 201
            assert client.post("/api/orgs", json={"name": "Ana Ltd"}).status_code == 201
            client.ids = [client.post("/api/incidents", json={"title": "t", "alerts": "cart: slow", "telemetryText": LINES}).json()["incident"]["id"] for _ in range(2)]
            client.keep = dict(client.cookies)
            yield client
        guard.limiter.reset()


def send(c, method, url, content):
    guard.limiter.reset()
    c.cookies.clear()
    c.cookies.update(c.keep)
    url = url.replace("INCIDENT", c.ids[0]).replace("OTHER", c.ids[1])
    return c.request(method, url, content=content if isinstance(content, bytes) or content is None else json.dumps(content).encode(), headers={"content-type": "application/json", "authorization": "Bearer hook-test-token"})


def counts(url):
    with psycopg.connect(url) as conn:  # refused remediation steps are written to the audit log on purpose
        return conn.execute("""SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM organizations), (SELECT count(*) FROM invitations), (SELECT count(*) FROM incidents), (SELECT count(*) FROM investigations),
            (SELECT count(*) FROM decisions), (SELECT count(*) FROM telemetry_connections), (SELECT count(*) FROM remediation_requests), (SELECT count(*) FROM audit_log WHERE action<>'remediation_refused')""").fetchone()


DEEP = 60_000
BROKEN = {
    "nested lists": (b'{"a":' + b"[" * DEEP + b"]" * DEEP + b"}", "nested too deeply"),
    "nested objects": (b'{"a":' * 40_000 + b"1" + b"}" * 40_000, "nested too deeply"),
    "just over the limit": (b'{"a":' + b"[" * body.MAX_DEPTH + b"]" * body.MAX_DEPTH + b"}", "nested too deeply"),
    "zero character": (b'{"a":"SECRET\\u0000"}', "cannot be stored"),
    "zero character in a name": (b'{"SECRET\\u0000":1}', "cannot be stored"),
    "zero character inside": (b'{"a":[{"b":"SECRET\\u0000"}]}', "cannot be stored"),
    "half a character": (b'{"a":"SECRET\\ud800"}', "cannot be stored"),
    "a very long number": (b'{"a":' + b"9" * 5000 + b"}", "invalid JSON"),
    "no UTF-8": (b'{"a":"SECRET\xff"}', "invalid JSON"),
    "no JSON": (b"{SECRET", "invalid JSON"),
    "nothing": (b"", "invalid JSON"),
    "a list": (b'["SECRET"]', ""), "a text": (b'"SECRET"', ""), "a number": (b"1", ""), "null": (b"null", ""),
}


@pytest.mark.parametrize("name", BROKEN)
def test_a_malformed_body_is_refused_everywhere(c, test_db_url, name):
    content, word = BROKEN[name]
    before = counts(test_db_url)
    for method, url in ADDRESSES:
        r = send(c, method, url, content)
        assert r.status_code == 400 and word in r.json()["error"] and "SECRET" not in r.text, (url, r.status_code, r.text[:200])
    assert counts(test_db_url) == before


def test_every_address_that_reads_a_body_is_in_the_list(c):
    """A new address has to use the shared check and be added above. Refusing a list shows that it reads JSON."""
    known = {(m, re.sub("INCIDENT|OTHER|accept|" + NOBODY, "*", u)) for m, u in ADDRESSES}
    no_body = {"/api/webhooks/github/*", "/api/orgs/close", "/api/monitoring/github", "/api/monitoring/alerts/test", "/api/monitoring/slack/start", "/api/incidents/*/ack", "/api/incidents/*/agent", "/api/orgs/invitations/*/resend", "/api/auth/logout", "/api/evaluate", "/api/telemetry/connections/*/key", "/api/incidents/*/remediation/*/dry-run", "/api/incidents/*/remediation/*/recovery"}
    found = {(m, re.sub(r"\{\w+\}", "*", r.path)) for r in c.app.routes for m in getattr(r, "methods", None) or () if m in ("POST", "PUT", "PATCH") and r.path.startswith("/api/") and "/otlp/" not in r.path}
    # The GitHub webhook reads its body only after its signature was checked: test_changes.py
    assert found - {(m, u) for m, u in found if u in no_body} == known


GOOD = {
    "/api/orgs": {"name": "Another Ltd"},
    "/api/orgs/invitations": {"email": "eve@example.com", "role": "auditor"},
    "/api/incidents": {"title": "t", "alerts": "a: b", "telemetryText": LINES},
    "/api/decisions": {"incidentId": "?", "action": "correct", "correction": {"service": "s", "cause": "c"}, "hypothesisIndex": 0},
    "/api/recovery": {"incidentId": "?", "service": "cart", "afterText": "10:02:14 [log] cart: ok"},
    "/api/auth/signup": {"email": "new@example.com", "password": PW, "name": "New"},
    HOOK: {"groupKey": "g", "alerts": [{"labels": {"alertname": "a"}, "annotations": {"summary": "s"}}], "commonLabels": {"alertname": "a"}},
}
WRONG = [
    ("/api/orgs", {"name": {"a": 1}}), ("/api/orgs", {"name": ["ab"]}), ("/api/auth/signup", {"name": {"a": 1}}),
    ("/api/orgs/invitations", {"role": {"a": 1}}), ("/api/orgs/invitations", {"role": ["owner"]}),
    ("/api/decisions", {"action": {"a": 1}}), ("/api/decisions", {"action": ["confirm"]}), ("/api/decisions", {"correction": "text"}), ("/api/decisions", {"correction": [1]}),
    ("/api/decisions", {"hypothesisIndex": 10**30}), ("/api/decisions", {"hypothesisIndex": -(2**40)}), ("/api/decisions", {"observedIndex": 2**31}),
    ("/api/incidents", {"telemetryText": f"10:02:14 [span] cart: Call = {'9' * 400}"}), ("/api/recovery", {"afterText": f"10:02:14 [span] cart: Call = {'9' * 400}"}),
    (HOOK, {"alerts": [{"labels": "text"}]}), (HOOK, {"alerts": [{"labels": {}, "annotations": [1]}]}), (HOOK, {"commonLabels": "text"}), (HOOK, {"telemetryText": f"10:02:14 [span] cart: Call = {'9' * 400}"}),
]


@pytest.mark.parametrize("url,wrong", WRONG, ids=lambda v: v if isinstance(v, str) else json.dumps(v)[:40])
def test_a_value_of_the_wrong_kind_is_refused(c, test_db_url, url, wrong):
    before = counts(test_db_url)
    r = send(c, "POST", url, GOOD[url] | {"incidentId": c.ids[0]} | wrong)
    assert r.status_code == 400 and r.json()["error"], (r.status_code, r.text[:200])
    assert counts(test_db_url) == before


@pytest.mark.parametrize("url,status", [
    ("/api/decisions?incidentId=%00", 404), ("/api/decisions?incidentId=a%00b", 404), ("/api/audit/export?incidentId=%00", 404), ("/api/incidents/%00/runs", 404), ("/api/incidents/%00/remediation", 404),
    ("/api/telemetry/logs?end=0001-01-01", 400), ("/api/telemetry/metrics?end=0001-01-01", 400), ("/api/telemetry/traces?end=0001-01-01T00:00:00%2B14:00", 400), ("/api/telemetry/logs?service=%00", 400)])
def test_malformed_values_in_the_address(c, url, status):
    assert send(c, "GET", url, None).status_code == status


@pytest.mark.parametrize("method,url", ADDRESSES)
def test_a_body_over_the_size_limit_is_refused(c, method, url):
    assert send(c, method, url, b'{"a":"' + b"x" * guard.max_body_bytes() + b'"}').status_code == 413


def test_a_malformed_body_does_not_replace_the_check_of_the_login(c):
    c.cookies.clear()
    for method, url in ADDRESSES:
        if "/auth/" not in url and url not in (HOOK, "/api/invitations/preview"):
            assert c.request(method, url, content=b"[" * DEEP).status_code == 401, url
    assert c.post(HOOK, content=b"[" * DEEP).status_code == 401


def test_normal_text_in_any_language_still_works(c):
    text = "Zeile\r\n\tकारण स्पष्ट है, 原因, 👩\u200d🔧 \x1b[31mred\x1b[0m"
    r = send(c, "POST", "/api/incidents", {"title": text, "alerts": "cart: " + text.replace("\r\n", " "), "telemetryText": LINES, "extra": json.loads("[" * (body.MAX_DEPTH - 1) + "]" * (body.MAX_DEPTH - 1))})
    assert r.status_code == 200 and "👩\u200d🔧" in r.json()["incident"]["title"] and r.json()["parsedItems"] == 2
    r = send(c, "POST", "/api/decisions", {"incidentId": c.ids[0], "action": "correct", "correction": {"service": "cart", "cause": text}})
    assert r.status_code == 200 and r.json()["state"] == "corrected"
