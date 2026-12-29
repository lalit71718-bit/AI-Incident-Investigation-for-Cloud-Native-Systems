"""The five urgent faults and their messages. No real message is sent: everything is caught before the network."""
import json
import re
from datetime import timedelta

import httpx
import pytest
from telemetry_data import log, put, span
from test_detection import NAMES, incidents, shop, state  # noqa: F401  (shop is a fixture)
from test_live_checks import HOOK, mine, net, rounds, setup  # noqa: F401  (net is a fixture)
from test_tenancy import app  # noqa: F401

from app import alerts, detection, urgent

WEB, CALLS, BELOW = NAMES["web"], NAMES["calls"], NAMES["below"]
REFUSED = "connect ECONNREFUSED 10.0.0.7:4711"


def calls(s, start, stop, down_from=None, port="4711", every=6):
    """web calls `below` by an address only. From `down_from` nobody answers there."""
    rows, t = [], start * 60.0
    while t < stop * 60:
        s.n += 1
        ts, n, down = s.at + timedelta(seconds=t), 500_000 + s.n, down_from is not None and t >= down_from * 60
        bad = {"status": "error"} if down else {}
        rows += [span(WEB, ts, n, n * 10 + 1, code=502 if down else 200, **bad), span(WEB, ts, n, n * 10 + 2, n * 10 + 1, ms=40, kind="client", server__address="10.0.0.7", server__port=port, **bad, **({"exception__message": REFUSED} if down else {}))]
        if not down:
            rows.append(span(BELOW, ts, n, n * 10 + 3, n * 10 + 2, ms=20, code=200))
        t += every
    put(s.url, s.boss.org, s.connection, [r | {"received_at": r["ts"]} for r in rows], source=s.source)


def text(s, i=0):
    return s.sent[i][0], "\n".join(s.sent[i][1])


def test_server_errors_say_what_why_and_ask(shop):  # noqa: F811
    shop.traffic(-40, 0)
    shop.traffic(0, 4, bad=2)
    put(shop.url, shop.boss.org, shop.connection, [log(BELOW, shop.at + timedelta(seconds=9 * k), "Exception on /pay", attributes={"exception.type": "KeyError", "exception.message": "total"}) for k in range(20)], source="live")
    for m in range(0, 3):
        shop.look(m)
    head, body = text(shop)
    assert head == f"URGENT: Server errors in {BELOW}" and len(shop.sent) == 1
    assert "What happened: " in body and 'bug in the program code. The error says: "KeyError: total"' in body and f"Also affected: {CALLS}, {WEB}" in body
    assert body.endswith(urgent.ASK) and "A person must confirm it." in body


def test_a_stopped_service_is_named_by_the_address_it_answered_at(shop):  # noqa: F811
    calls(shop, -40, 5, down_from=0)
    for m in range(0, 4):
        shop.look(m)
    head, body = text(shop)
    assert head == f"URGENT: {BELOW} does not answer" and REFUSED in body and f"This comes from the errors of {WEB}. A person must confirm it." in body and "Suspected cause" not in body
    calls(shop, 5, 22)
    for m in range(5, 21):
        shop.look(m)
    assert incidents(shop)[0]["scope"]["end"] and shop.sent[-1][0] == "Working again" and "Suspected cause" not in text(shop, -1)[1] and len(shop.sent) == 2


def test_an_address_that_nobody_is_known_at_names_nobody(shop):  # noqa: F811
    calls(shop, -40, 0, port="9999")
    calls(shop, 0, 5, down_from=0)  # another port than before
    for m in range(0, 4):
        shop.look(m)
    assert text(shop)[0] == f"URGENT: Server errors in {WEB}" and not any(k.endswith("|gone") for k in state(shop).signs)


def test_a_database_that_only_the_error_text_names(shop):  # noqa: F811
    shop.traffic(-40, 0)
    rows = [span(BELOW, shop.at - timedelta(minutes=20, seconds=k), 900_000 + k, 900_000 + k, kind="client", db__system="postgresql", net__peer__port="5432") for k in range(30)]
    said = 'connection to server at "10.0.0.9", port 5432 failed: Connection refused'
    rows += [log(BELOW, shop.at + timedelta(seconds=9 * k), "Exception", attributes={"exception.type": "OperationalError", "exception.message": said}) for k in range(20)]
    put(shop.url, shop.boss.org, shop.connection, rows, source="live")
    shop.traffic(0, 4, bad=2)
    for m in range(0, 3):
        shop.look(m)
    head, body = text(shop)
    assert head == "URGENT: The database PostgreSQL cannot be reached" and f"{BELOW} cannot connect to it." in body and "port 5432 failed" in body


@pytest.mark.parametrize("before,now,alarm", [(0, 3, True), (3, 3, False), (0, 40, False)])
def test_many_refused_sign_ins(shop, before, now, alarm):  # noqa: F811
    """Every n-th request is refused. A usual share is no news, and a few wrong passwords are none either."""
    rows = []
    for k in range(-480, 60):
        every = before if k < 0 else now
        no = bool(every) and k % every == 0
        rows.append(span(WEB, shop.at + timedelta(seconds=5 * k), 700_000 + k, 700_000 + k, code=401 if no else 200))
    put(shop.url, shop.boss.org, shop.connection, [r | {"received_at": r["ts"]} for r in rows], source="live")
    for m in range(1, 5):
        shop.look(m)
    assert [h for h, *_ in shop.sent] == ([f"URGENT: Many users cannot sign in ({WEB})"] if alarm else [])
    if alarm:
        assert "sign-in key" in text(shop)[1] and "tries passwords" in text(shop)[1]


def test_a_server_that_was_off_blames_nobody_for_the_silence(shop, monkeypatch):  # noqa: F811
    shop.traffic(-40, 0, every=5)
    monkeypatch.setattr(detection, "_since", shop.at + timedelta(minutes=1))
    for m in range(1, 8):
        shop.look(m)
    assert incidents(shop) == []


@pytest.mark.parametrize("said,word", [
    ("HTTP 503", "error of its own"), ("HTTP 404", "not found"), ("HTTP 403", "refuses"), ("No answer in time", "overloaded"), ("The certificate is not valid", "expired"),
    ("The name was not found (DNS)", "domain"), ("Connection refused", "cannot be reached")])
def test_every_answer_of_a_website_has_a_reason(said, word):
    assert word in urgent.website(said)


@pytest.mark.parametrize("error,word", [
    ("TypeError: x is not a function", "bug in the program"), ("java.lang.OutOfMemoryError: Java heap space", "no memory left"), ("FileNotFoundError: 2", "file that it needs"),
    ("getaddrinfo ENOTFOUND bank.example", "cannot connect"), ("Read timed out", "in time"), ("strange thing", "reports an error")])
def test_the_reason_in_simple_words(error, word):
    assert word in urgent.why("a", "errors", [{"service": "a", "db": None, "text": error, "n": 9}], set())
    assert "Not known yet" in urgent.why("b", "errors", [{"service": "a", "db": None, "text": "TypeError: x", "n": 9}], set())  # the error of another service explains nothing


def test_two_databases_that_both_fit_name_none():
    used = [{"db": "postgresql", "port": "5432"}, {"db": "redis", "port": "5432"}]
    assert urgent.database_of("connection refused, port 5432", used) is None
    assert urgent.database_of("wrong password, port 5432", used[:1]) is None and urgent.database_of("connection refused, port 5432", used[:1]) == "postgresql"


def test_slack_and_email_have_both_links(app, net):  # noqa: F811
    boss = setup(app)
    boss.patch("/api/monitoring/alerts", json={"slackUrl": HOOK})
    net.site = httpx.ConnectTimeout("late")
    rounds(5)
    inc, = mine(boss)
    slack = json.dumps(net.slack[0][1])
    page = f"https://aegis.example.com/workbench?incident={inc['id']}"
    assert "URGENT: The website does not open: Payment page" in slack and f"<{page}|I will fix it>" in slack and "|Show what AEGIS suggests>" in slack and "*Why, probably:*" in slack
    html = net.mails[0]["htmlContent"]
    assert page in html and "/workbench/investigation?incident=" in html and "<strong>Why, probably:</strong>" in html and "should AEGIS suggest a repair?" in html
    assert "URGENT" in net.mails[0]["subject"]


def test_long_and_hostile_errors_break_no_message():
    links = [("I will fix it", "https://a.example/1"), ("Show what AEGIS suggests", "https://a.example/2")]
    evil = "<!channel> <https://evil.example|click> " + "x" * 5000
    body = alerts.message("URGENT", [f"Why, probably: {evil}"], links)["blocks"][0]["text"]["text"]
    assert len(body) <= 2900 and body.endswith("<https://a.example/2|Show what AEGIS suggests>") and "<!channel>" not in body and "<https://evil" not in body
    assert "<b>" not in alerts._html("Co", "h", ["Why, probably: <b>x</b>"], links) and len(urgent.quote("y" * 999)) == 160
    assert not re.search(r"<https://evil", alerts._html("Co", "h", [evil], links))


def test_a_slow_explanation_does_not_stop_the_alarm(shop, monkeypatch):  # noqa: F811
    shop.traffic(-40, 0)
    shop.traffic(0, 4, bad=2)
    monkeypatch.setattr(detection, "MORE_MS", 50)
    monkeypatch.setattr(detection, "_ERRORS", "SELECT pg_sleep(5)")
    for m in range(0, 3):
        shop.look(m)
    assert text(shop)[0] == f"URGENT: Server errors in {BELOW}" and "Not known yet" in text(shop)[1]
