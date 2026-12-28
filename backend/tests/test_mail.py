"""Invitation emails. The email service is replaced; nothing leaves the computer."""
import httpx
import psycopg
import pytest
from test_tenancy import PW, app, join, person  # noqa: F401  (app is a fixture)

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


@pytest.mark.parametrize("key,answer,reason", [
    ("xsmtpsib-abc", {"message": "Key not found"}, "is an SMTP key"),
    ("xkeysib-abc", {"message": "We have detected you are using an unrecognised IP address 203.0.113.9"}, "IP address is not authorized"),
    ("xkeysib-abc", {"message": "Key not found"}, "the key was not accepted"),
    ("xkeysib-abc", ["odd"], "the key was not accepted"),
    ("xkeysib-abc", None, "the key was not accepted"),
])
def test_the_log_says_why_the_service_refused(app, box, monkeypatch, caplog, key, answer, reason):  # noqa: F811
    monkeypatch.setenv("AEGIS_MAIL_KEY", key)
    monkeypatch.setattr(mail.httpx, "post", lambda *a, **k: httpx.Response(401, json=answer) if answer else httpx.Response(401, text="<html>"))
    r = person(app, "ana", "Blue Bakery").post("/api/orgs/invitations", json=INVITE).json()
    assert r["emailed"] is False and "401: " in caplog.text and reason in caplog.text
    assert not any(x in caplog.text for x in (key, "203.0.113.9", "new@example.com", r["token"]))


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


# ---------- resend and status ----------

def status(c):
    return {i["email"]: i["status"] for i in c.get("/api/orgs/workspace").json()["invitations"]}


def end(test_db_url, iid):
    with psycopg.connect(test_db_url) as c:
        c.execute("update invitations set expires_at=now() - interval '1 minute' where id=%s", (iid,))


def test_resend_sends_a_new_link_and_the_old_one_stops(app, box):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    old = boss.post("/api/orgs/invitations", json=INVITE).json()
    new = boss.post(f"/api/orgs/invitations/{old['id']}/resend", json={}).json()
    assert new["emailed"] is True and new["id"] == old["id"] and new["token"] != old["token"] and new["role"] == "developer"
    assert len(box.sent) == 2 and new["token"] in box.sent[1]["htmlContent"] and old["token"] not in box.sent[1]["htmlContent"]
    assert status(boss) == {"new@example.com": "pending"}
    c = person(app, "new")
    assert c.post("/api/invitations/accept", json={"token": old["token"]}).status_code == 404
    assert c.post("/api/invitations/accept", json={"token": new["token"]}).status_code == 200
    assert c.post("/api/invitations/accept", json={"token": new["token"]}).status_code == 404  # used up
    assert boss.post(f"/api/orgs/invitations/{old['id']}/resend", json={}).status_code == 404


def test_expired_invitation_is_shown_and_can_be_sent_again(app, box, test_db_url):  # noqa: F811
    boss, c = person(app, "ana", "Blue Bakery"), person(app, "new")
    old = boss.post("/api/orgs/invitations", json=INVITE).json()
    end(test_db_url, old["id"])
    assert status(boss) == {"new@example.com": "expired"}
    assert c.post("/api/invitations/accept", json={"token": old["token"]}).status_code == 404
    new = boss.post(f"/api/orgs/invitations/{old['id']}/resend", json={}).json()
    assert status(boss) == {"new@example.com": "pending"}
    assert c.post("/api/invitations/accept", json={"token": new["token"]}).status_code == 200


def test_status_of_every_answer(app, box):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    made = {n: boss.post("/api/orgs/invitations", json={"email": f"{n}@example.com", "role": "sre"}).json() for n in ("yes", "no", "gone", "open")}
    person(app, "yes").post("/api/invitations/accept", json={"token": made["yes"]["token"]})
    person(app, "no").post("/api/invitations/decline", json={"token": made["no"]["token"]})
    boss.delete(f"/api/orgs/invitations/{made['gone']['id']}")
    want = {"yes@example.com": "accepted", "no@example.com": "declined", "gone@example.com": "revoked", "open@example.com": "pending"}
    assert status(boss) == want
    assert person(app, "gone").post("/api/invitations/accept", json={"token": made["gone"]["token"]}).status_code == 404
    assert boss.post(f"/api/orgs/invitations/{made['gone']['id']}/resend", json={}).status_code == 404
    boss.post("/api/orgs/invitations", json={"email": "GONE@example.com", "role": "sre"})
    boss.post("/api/orgs/invitations", json={"email": "gone@example.com", "role": "auditor"})
    rows = [i for i in boss.get("/api/orgs/workspace").json()["invitations"] if i["email"] == "gone@example.com"]
    assert [(i["status"], i["role"]) for i in rows] == [("pending", "auditor")]  # one line per address, one open invitation


def test_who_may_resend(app, box):  # noqa: F811
    boss, rival = person(app, "ana", "Blue Bakery"), person(app, "ben", "Rival")
    admin, dev = join(app, boss, "adam", "admin"), join(app, boss, "dev", "developer")
    owner_invite = boss.post("/api/orgs/invitations", json={"email": "o@example.com", "role": "owner"}).json()
    url, n = f"/api/orgs/invitations/{owner_invite['id']}/resend", len(box.sent)
    assert rival.post(url, json={}).status_code == 404  # another company
    assert dev.post(url, json={}).status_code == 403
    assert admin.post(url, json={}).status_code == 403  # an owner's invitation is above an admin
    assert len(box.sent) == n and status(rival) == {}
    assert dev.get("/api/orgs/workspace").json()["invitations"] == []
    assert person(app, "o").post("/api/invitations/accept", json={"token": owner_invite["token"]}).status_code == 200  # the refused tries changed nothing


@pytest.mark.parametrize("known", [False, True], ids=["registers", "logs in"])
def test_from_the_link_in_the_email_to_the_company(app, box, known):  # noqa: F811
    from fastapi.testclient import TestClient

    boss = person(app, "ana", "Blue Bakery")
    if known:
        person(app, "new")
    boss.post("/api/orgs/invitations", json=INVITE)
    token = box.sent[-1]["htmlContent"].split("/invite#")[1].split('"')[0]
    c = TestClient(app)
    assert c.post("/api/invitations/accept", json={"token": token}).status_code == 401  # an account is needed
    assert c.post("/api/invitations/preview", json={"token": token}).json()["company"] == "Blue Bakery"
    r = c.post("/api/auth/login", json={"email": "new@example.com", "password": PW}) if known else c.post("/api/auth/signup", json={"email": "new@example.com", "password": PW, "name": "New"})
    assert r.status_code in (200, 201)
    assert c.post("/api/invitations/accept", json={"token": token}).status_code == 200
    org = c.get("/api/auth/me").json()["org"]
    assert (org["name"], org["role"]) == ("Blue Bakery", "developer")


def test_resend_with_a_failed_email_still_gives_the_new_link(app, box, caplog):  # noqa: F811
    boss = person(app, "ana", "Blue Bakery")
    old = boss.post("/api/orgs/invitations", json=INVITE).json()
    box.status = 500
    new = boss.post(f"/api/orgs/invitations/{old['id']}/resend", json={}).json()
    assert new["emailed"] is False and new["emailNote"] and new["token"] not in caplog.text
    assert person(app, "new").post("/api/invitations/accept", json={"token": new["token"]}).status_code == 200
