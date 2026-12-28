"""Invitation emails. The email service is replaced; nothing leaves the computer."""
import httpx
import pytest
from test_tenancy import app, join, person  # noqa: F401  (app is a fixture)

from app import mail

INVITE = {"email": "new@example.com", "role": "developer"}


@pytest.fixture()
def box(monkeypatch):
    sent = []

    def post(url, headers, json, timeout):
        sent.append({"url": url, "key": headers["api-key"], **json})
        return httpx.Response(box.status)

    box = type("Box", (), {"sent": sent, "status": 201})()
    monkeypatch.setattr(mail.httpx, "post", post)
    for k, v in {"AEGIS_MAIL_KEY": "test-key", "AEGIS_MAIL_FROM": "aegis@example.com", "AEGIS_WEB_URL": "https://aegis.example.com/"}.items():
        monkeypatch.setenv(k, v)
    return box


def test_email_names_company_role_and_inviter(app, box):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    r = boss.post("/api/orgs/invitations", json=INVITE, headers={"origin": "https://evil.example", "host": "evil.example"})
    assert r.status_code == 201 and r.json()["emailed"] is True
    m, = box.sent
    assert m["to"] == [{"email": "new@example.com"}] and m["subject"] == "Blue Bakery invites you to AEGIS as Developer"
    for part in ("Blue Bakery", "Developer", "ana@example.com", "7 days", f"https://aegis.example.com/invite#{r.json()['token']}"):
        assert part in m["htmlContent"], part
    assert "evil.example" not in str(m)
    assert boss.get("/api/orgs/workspace").json()["sendsEmail"] is True


@pytest.mark.parametrize("missing", ["AEGIS_MAIL_KEY", "AEGIS_MAIL_FROM", "AEGIS_WEB_URL"])
def test_without_settings_the_link_still_works(app, box, monkeypatch, missing):  # noqa: F811
    monkeypatch.delenv(missing)
    boss = person(app, "ana", "Blue Bakery")
    r = boss.post("/api/orgs/invitations", json=INVITE).json()
    assert r["emailed"] is False and r["token"] and not box.sent
    assert boss.get("/api/orgs/workspace").json()["sendsEmail"] is False


def test_web_address_must_be_https(box, monkeypatch):
    monkeypatch.setenv("AEGIS_WEB_URL", "http://aegis.example.com")
    assert not mail.enabled()


def test_a_failed_email_keeps_the_invitation_and_no_secret_is_logged(app, box, monkeypatch, caplog):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    box.status = 401
    a = boss.post("/api/orgs/invitations", json=INVITE).json()

    def down(*_, **__):
        raise httpx.ConnectTimeout("no answer")

    monkeypatch.setattr(mail.httpx, "post", down)
    b = boss.post("/api/orgs/invitations", json={**INVITE, "email": "two@example.com"}).json()
    assert a["emailed"] is b["emailed"] is False
    assert len(boss.get("/api/orgs/workspace").json()["invitations"]) == 2
    assert "email" in caplog.text and not any(x in caplog.text for x in (a["token"], b["token"], "test-key"))


def test_company_name_is_text_and_cannot_advertise_a_website(app, box):  # noqa: F811
    boss = person(app, "ana", "<b>Bold</b> & {Co}")
    boss.post("/api/orgs/invitations", json=INVITE)
    assert "&lt;b&gt;Bold&lt;/b&gt; &amp; {Co}" in box.sent[0]["htmlContent"] and "<b>Bold" not in box.sent[0]["htmlContent"]
    for n, name in enumerate(("Win at evil.example", "see https://evil", "www.evil", "evil.com/prize")):
        r = person(app, f"spam{n}", name).post("/api/orgs/invitations", json=INVITE).json()
        assert r["emailed"] is False and r["token"], name
    assert len(box.sent) == 1


def test_daily_limits(app, box, monkeypatch):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    got = [boss.post("/api/orgs/invitations", json=INVITE).json()["emailed"] for _ in range(4)]
    assert got == [True, True, True, False]
    monkeypatch.setenv("AEGIS_MAIL_PER_DAY", "4")
    got = [boss.post("/api/orgs/invitations", json={**INVITE, "email": f"p{n}@example.com"}).json()["emailed"] for n in range(2)]
    assert got == [True, False]


def test_only_people_who_manage_members_can_send(app, box):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    dev = join(app, boss, "dev", "developer")
    n = len(box.sent)
    assert dev.post("/api/orgs/invitations", json=INVITE).status_code == 403 and len(box.sent) == n
