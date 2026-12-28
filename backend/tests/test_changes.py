"""Code changes from GitHub: signature, reading, matching to services, and companies kept apart."""
import hashlib
import hmac
import json
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from test_tenancy import app, incident, join, person  # noqa: F401

from app import changes


def message(sha="a" * 40, files=("services/payment/src/card.py",), text="Update card validation\n\nlong text", branch="main", **more):
    return {"ref": f"refs/heads/{branch}", "after": sha, "deleted": False, "repository": {"full_name": "blue/shop", "default_branch": "main"}, "pusher": {"name": "kim", "email": "kim@example.com"},
            "head_commit": {"id": sha, "message": text, "url": f"https://github.com/blue/shop/commit/{sha}"}, "commits": [{"added": [], "modified": list(files), "removed": []}]} | more


def deliver(app, s, value, event="push", form=False, secret=None):  # noqa: F811
    raw = urlencode({"payload": json.dumps(value)}).encode() if form else json.dumps(value).encode()
    sign = "sha256=" + hmac.new((secret or s["secret"]).encode(), raw, hashlib.sha256).hexdigest()
    return TestClient(app).post(s["path"], content=raw, headers={"content-type": "application/x-www-form-urlencoded" if form else "application/json", "x-github-event": event, "x-hub-signature-256": sign})


@pytest.fixture()
def boss(app):  # noqa: F811
    return person(app, "ana", "Blue Bakery")


def connect(c):
    r = c.post("/api/monitoring/github")
    assert r.status_code == 201
    return r.json()


def test_a_push_appears_next_to_the_incident(app, boss):  # noqa: F811
    s = connect(boss)
    assert deliver(app, s, {"repository": {"full_name": "blue/shop"}, "zen": "x"}, "ping").json() == {"stored": False}
    assert boss.get("/api/monitoring").json()["code"][0]["repo"] == "blue/shop"
    assert deliver(app, s, message(), form=True).json() == {"stored": True}
    assert deliver(app, s, message()).json() == {"stored": False}  # sent twice
    assert deliver(app, s, message("b" * 40, branch="feature")).json() == {"stored": False}
    iid = incident(boss)
    d = boss.get(f"/api/incidents/{iid}/changes").json()
    (c,) = d["changes"]
    assert d["connected"] and c["message"] == "Update card validation" and c["author"] == "kim" and c["after"] is False
    assert "kim@example.com" not in json.dumps(d) and "secret" not in boss.get("/api/monitoring").text


def test_only_github_can_write(app, boss):  # noqa: F811
    s = connect(boss)
    assert deliver(app, s, message(), secret="wrong").status_code == 403
    assert TestClient(app).post(s["path"], json=message()).status_code == 403
    for path in ("/api/webhooks/github/nonsense", "/api/webhooks/github/00000000-0000-0000-0000-000000000009"):
        assert deliver(app, s | {"path": path}, message()).status_code == 403
    for bad in ("[1]", "{", "\"a\""):
        raw = bad.encode()
        r = TestClient(app).post(s["path"], content=raw, headers={"content-type": "application/json", "x-github-event": "push", "x-hub-signature-256": "sha256=" + hmac.new(s["secret"].encode(), raw, hashlib.sha256).hexdigest()})
        assert r.status_code == 400
    for odd in ({}, message(sha="zz"), message(commits="x"), message(head_commit=None), message(repository=[]), message(pusher=3)):
        assert deliver(app, s, odd).status_code == 200
    assert deliver(app, s, message("c" * 40, text="use key " + "AKIA" + "ABCDEFGHIJKLMNOP now")).status_code == 200
    assert "AKIA" + "ABCDEFGHIJKLMNOP" not in boss.get(f"/api/incidents/{incident(boss)}/changes").text


def test_companies_and_roles(app, boss):  # noqa: F811
    dev, other = join(app, boss, "dev", "developer"), person(app, "eve", "Red Bakery")
    s = connect(boss)
    deliver(app, s, message())
    iid = incident(boss)
    assert dev.post("/api/monitoring/github").status_code == 403 and dev.get(f"/api/incidents/{iid}/changes").status_code == 200
    assert other.get(f"/api/incidents/{iid}/changes").status_code == 404 and other.delete(f"/api/monitoring/github/{s['id']}").status_code == 404
    assert other.get(f"/api/incidents/{incident(other)}/changes").json() == {"changes": [], "connected": False}
    assert boss.delete(f"/api/monitoring/github/{s['id']}").status_code == 200
    assert deliver(app, s, message("d" * 40)).status_code == 403


@pytest.mark.parametrize("repo,files,service,yes", [
    ("a/shop", ["src/payment/main.go"], "payment-service", True), ("a/shop", ["src/PaymentService/x.cs"], "payment", True), ("a/payment-svc", ["README.md"], "payment-service", True),
    ("a/shop", ["lib/payment.py"], "payment-service", True), ("a/shop", ["src/payments-report/x.go"], "payment-service", False), ("a/shop", ["docs/readme.md"], "cart", False), ("a/shop", ["src/cart/x"], "db:postgresql", False)])
def test_which_service_a_change_touches(repo, files, service, yes):
    assert changes.touches(repo, files, service) is yes
