"""Company B must never read or change Company A's data. Real PostgreSQL, login required, Gemini unset."""
import json

import psycopg
import pytest
from fastapi.testclient import TestClient
from throwaway import database

from app import auth, config, guard, tenancy

PW = "correct horse battery"
SECRET = "zebra-gateway"  # appears only in Company A's incident


@pytest.fixture()
def app(test_db_url, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "1")
    monkeypatch.delenv("AEGIS_PUBLIC", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from app import main

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    monkeypatch.setattr(guard, "check_rate", lambda *a, **k: 0)  # limits have their own tests
    guard.limiter.reset()
    with TestClient(main.app):
        with psycopg.connect(test_db_url) as conn:
            conn.execute("delete from users")
        auth.forget_everyone()
        yield main.app


def person(app, name, company=None):
    c = TestClient(app)
    c.email = f"{name}@example.com"
    assert c.post("/api/auth/signup", json={"email": c.email, "password": PW, "name": name}).status_code == 201
    c.uid = c.get("/api/auth/me").json()["user"]["id"]
    if company:
        c.org = c.post("/api/orgs", json={"name": company}).json()["org"]["id"]
    return c


def join(app, boss, name, role):
    token = boss.post("/api/orgs/invitations", json={"email": f"{name}@example.com", "role": role}).json()["token"]
    c = person(app, name)
    assert c.post("/api/invitations/accept", json={"token": token}).status_code == 200
    return c


def incident(c):
    r = c.post("/api/incidents", json={"title": f"{SECRET} down", "alerts": f"{SECRET}: errors", "telemetryText": f"10:02:14 [log] {SECRET}: ERROR timeout\n10:02:15 [span] {SECRET}: Call = 2900"})
    assert r.status_code == 200, r.text
    return r.json()["incident"]["id"]


def decide(c, iid, action, **k):
    return c.post("/api/decisions", json={"incidentId": iid, "action": action, "title": "t", **k})


@pytest.fixture()
def two(app):
    a, b = person(app, "ana", "Company A"), person(app, "ben", "Company B")
    iid = incident(a)
    assert a.post("/api/investigate", json={"incidentId": iid}).status_code == 200
    return a, b, iid


# ---------- isolation ----------

def test_b_cannot_read_anything_of_a(two):
    a, b, iid = two
    assert decide(a, iid, "confirm").status_code == 200
    assert SECRET in a.get("/api/investigate").text
    assert SECRET not in b.get("/api/investigate").text
    for url in (f"/api/decisions?incidentId={iid}", f"/api/audit/export?incidentId={iid}", f"/api/audit/export?incidentId={iid}&format=csv"):
        assert a.get(url).status_code == 200
        r, unknown = b.get(url), b.get(url.replace(iid, "sub-nope"))
        assert r.status_code == 404 and r.text == unknown.text  # not even told that it exists
    assert a.get("/api/stats").json()["runs"] == 1 and b.get("/api/stats").json()["runs"] == 0
    assert b.get("/api/platform").json()["runs"]["total"] == 0
    space = b.get("/api/orgs/workspace").text
    assert "ana@example.com" not in space and "Company A" not in space


def test_b_cannot_change_anything_of_a(two, test_db_url):
    a, b, iid = two

    def snapshot():
        with psycopg.connect(test_db_url) as c:
            return [c.execute(q, (a.org,)).fetchall() for q in (
                "select count(*) from investigations where org_id=%s", "select count(*) from decisions where org_id=%s",
                "select count(*) from audit_log where org_id=%s", "select user_id,role from memberships where org_id=%s", "select name from organizations where id=%s")]

    before = snapshot()
    assert b.post("/api/investigate", json={"incidentId": iid}).status_code == 404
    assert b.post("/api/investigate?stream=1", json={"incidentId": iid}).status_code == 404
    for action in ("confirm", "reject", "approve", "block"):
        assert decide(b, iid, action).status_code == 404
    assert decide(b, iid, "correct", correction={"service": "x", "cause": "y"}).status_code == 404
    assert b.post("/api/recovery", json={"incidentId": iid, "service": "x"}).status_code == 404
    assert b.patch(f"/api/orgs/members/{a.uid}", json={"role": "auditor"}).status_code == 404
    assert b.delete(f"/api/orgs/members/{a.uid}").status_code == 404
    assert snapshot() == before


def test_b_cannot_enter_a_by_naming_it(two):
    a, b, iid = two
    for kw in ({"headers": {"x-aegis-org": a.org}}, {"params": {"org": a.org}}):
        for path in ("/api/investigate", "/api/orgs/workspace", "/api/stats", f"/api/decisions?incidentId={iid}"):
            if "params" in kw and "?" in path:
                continue
            assert b.get(path, **kw).status_code == 403
    assert b.patch("/api/orgs/current", json={"name": "Hacked"}, headers={"x-aegis-org": a.org}).status_code == 403
    assert b.post("/api/orgs/switch", json={"orgId": a.org}).status_code == 403
    b.cookies.set("aegis_org", a.org)  # a forged cookie falls back to the person's own company
    assert SECRET not in b.get("/api/investigate").text and b.get("/api/orgs/workspace").json()["org"]["name"] == "Company B"


def test_work_on_a_shared_sample_stays_private(two):
    a, b, _ = two
    sample = "inc-checkout-latency"
    a.post("/api/investigate", json={"incidentId": sample})
    assert decide(a, sample, "confirm").json()["state"] == "confirmed"
    seen = b.get(f"/api/decisions?incidentId={sample}").json()
    assert seen["entries"] == [] and seen["state"] == "no-diagnosis"
    assert "ana@example.com" not in b.get(f"/api/audit/export?incidentId={sample}").text


def test_invitations_of_a_cannot_be_withdrawn_by_b(two):
    a, b, _ = two
    inv = a.post("/api/orgs/invitations", json={"email": "new@example.com", "role": "sre"}).json()
    assert b.delete(f"/api/orgs/invitations/{inv['id']}").status_code == 404
    assert "new@example.com" not in b.get("/api/orgs/workspace").text
    assert a.delete(f"/api/orgs/invitations/{inv['id']}").status_code == 200


def test_same_alert_in_two_companies_makes_two_incidents():
    from app import webhook

    body = {"groupKey": "g", "alerts": [{"status": "firing", "startsAt": "t", "labels": {"alertname": "Down"}}]}
    ids = {webhook.build_incident(body, org)["incident"]["id"] for org in ("a", "b", "a")}
    assert len(ids) == 2


def test_database_itself_refuses_a_record_in_the_wrong_company(two, test_db_url):
    from app import db, repo

    a, b, iid = two
    with pytest.raises(psycopg.errors.RaiseException), db.connect(test_db_url) as c:
        repo.add_audit(c, b.org, iid, "confirm", "x")
    with pytest.raises(psycopg.errors.CheckViolation), psycopg.connect(test_db_url) as c:
        c.execute("update incidents set org_id=NULL where id=%s", (iid,))
    with pytest.raises(psycopg.errors.UniqueViolation), db.connect(test_db_url) as c:  # never merged into an existing incident
        repo.save_incident(c, {"id": iid, "title": "t", "window": "w", "alerts": [], "telemetry": []}, "submitted", org_id=b.org)


def test_evaluation_never_uses_company_incidents(two, test_db_url):
    from app import db, evaluate, repo

    with db.read(test_db_url) as c:
        assert all(i["source"] != "submitted" for i in repo.list_incidents(c, None))
        assert SECRET not in json.dumps([s["inc"] for s in evaluate.scenarios(c, True)])


# Endpoints that work without a company. Anything not listed here must depend on tenancy.require(...).
NO_COMPANY = {
    "/api/health", "/api/auth/signup", "/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/webhooks/alertmanager", "/api/webhooks/github/{source_id}",
    "/api/orgs", "/api/orgs/switch", "/api/orgs/closed", "/api/orgs/reopen", "/api/invitations/preview", "/api/invitations/{answer}",
    "/api/otlp/v1/{signal}",  # for machines: the connection key names the company (test_telemetry.py)
}


def test_every_endpoint_checks_the_company(app):
    seen = set()
    for r in app.routes:
        if not r.path.startswith("/api"):
            continue
        guarded = any(getattr(d.call, "permission", None) for d in r.dependant.dependencies)
        assert guarded or r.path in NO_COMPANY, f"{r.path} does not check the company"
        assert not (guarded and r.path in NO_COMPANY)
        seen.add(r.path)
    assert len(seen) > 15


def test_every_company_endpoint_refuses_strangers(app):
    nobody, homeless = TestClient(app), person(app, "homeless")
    for r in app.routes:
        if not r.path.startswith("/api") or r.path in NO_COMPANY:
            continue
        path = r.path.replace("{user_id}", nobody_id).replace("{invitation_id}", nobody_id).replace("{connection_id}", nobody_id).replace("{trace_id}", "a" * 32).replace("{record_id}", "1")
        for m in r.methods - {"HEAD"}:
            assert nobody.request(m, path, json={} if m != "GET" else None).status_code == 401, path
            res = homeless.request(m, path, json={} if m != "GET" else None)
            assert res.status_code == 403 and res.json()["code"] == "no_organization", path


nobody_id = "11111111-1111-1111-1111-111111111111"


# ---------- roles ----------

def test_who_may_do_what(app):
    owner = person(app, "ana", "Company A")
    # role: submit, investigate, confirm, approve, invite, rename
    table = {"admin": "yyyyyy", "manager": "yyyynn", "sre": "yyyynn", "developer": "yynnnn", "auditor": "nnnnnn"}
    for role, want in table.items():
        c, iid = join(app, owner, role, role), incident(owner)
        got = [
            c.post("/api/incidents", json={"title": "t", "alerts": "a"}).status_code,
            c.post("/api/investigate", json={"incidentId": iid}).status_code,
        ]
        owner.post("/api/investigate", json={"incidentId": iid})
        got.append(decide(c, iid, "confirm").status_code)
        decide(owner, iid, "confirm")
        got.append(decide(c, iid, "approve").status_code)
        got.append(c.post("/api/orgs/invitations", json={"email": f"x-{role}@example.com", "role": "auditor"}).status_code)
        got.append(c.patch("/api/orgs/current", json={"name": "Company A"}).status_code)
        assert "".join("n" if s == 403 else "y" for s in got) == want, (role, got)
        assert c.get(f"/api/decisions?incidentId={iid}").status_code == 200  # everyone in the company can read
        if role in ("developer", "auditor"):
            assert c.post("/api/recovery", json={"incidentId": iid, "service": "x"}).status_code == 403


def test_role_change_and_removal_take_effect_at_once(app):
    owner = person(app, "ana", "Company A")
    sre, iid = join(app, owner, "sam", "sre"), incident(owner)
    sre.post("/api/investigate", json={"incidentId": iid})
    assert sre.get("/api/auth/me").json()["org"]["role"] == "sre"
    assert owner.patch(f"/api/orgs/members/{sre.uid}", json={"role": "auditor"}).status_code == 200
    assert decide(sre, iid, "confirm").status_code == 403 and sre.get("/api/auth/me").json()["org"]["role"] == "auditor"
    assert owner.delete(f"/api/orgs/members/{sre.uid}").status_code == 200
    assert sre.get("/api/investigate").status_code == 403 and sre.get(f"/api/decisions?incidentId={iid}").status_code == 403


def test_changes_do_not_trust_the_cache(app, test_db_url):
    """As if another API process had removed the member: this one still has the old entry in memory."""
    owner = person(app, "ana", "Company A")
    sre = join(app, owner, "sam", "sre")
    assert sre.get("/api/investigate").status_code == 200
    with psycopg.connect(test_db_url) as c:
        c.execute("delete from memberships where user_id=%s", (sre.uid,))
    assert sre.post("/api/incidents", json={"title": "t", "alerts": "a"}).status_code == 403


def test_nobody_rises_above_their_own_role_and_one_owner_stays(app):
    owner = person(app, "ana", "Company A")
    admin = join(app, owner, "adam", "admin")
    assert admin.post("/api/orgs/invitations", json={"email": "x@example.com", "role": "owner"}).status_code == 403
    assert admin.patch(f"/api/orgs/members/{admin.uid}", json={"role": "owner"}).status_code == 403
    assert admin.patch(f"/api/orgs/members/{owner.uid}", json={"role": "auditor"}).status_code == 403
    assert admin.delete(f"/api/orgs/members/{owner.uid}").status_code == 403
    assert owner.patch(f"/api/orgs/members/{owner.uid}", json={"role": "admin"}).status_code == 409
    assert owner.delete(f"/api/orgs/members/{owner.uid}").status_code == 409
    assert owner.patch(f"/api/orgs/members/{admin.uid}", json={"role": "owner"}).status_code == 200
    assert owner.delete(f"/api/orgs/members/{owner.uid}").status_code == 200  # may leave now
    assert owner.get("/api/investigate").status_code == 403


# ---------- companies and invitations ----------

def test_one_person_in_two_companies_switches(two):
    a, b, iid = two
    token = a.post("/api/orgs/invitations", json={"email": b.email, "role": "developer"}).json()["token"]
    assert b.post("/api/invitations/accept", json={"token": token}).json()["company"] == "Company A"
    me = b.get("/api/auth/me").json()
    assert me["org"]["name"] == "Company A" and {o["name"] for o in me["orgs"]} == {"Company A", "Company B"}
    assert SECRET in b.get("/api/investigate").text
    assert b.post("/api/orgs/switch", json={"orgId": b.org}).status_code == 200
    assert SECRET not in b.get("/api/investigate").text
    # a page that still shows Company A says so, and acts there and not in Company B
    assert SECRET in b.get("/api/investigate", headers={"x-aegis-org": a.org}).text


def test_invitation_rules(app, test_db_url):
    a, eve = person(app, "ana", "Company A"), person(app, "eve")
    inv = lambda: a.post("/api/orgs/invitations", json={"email": "Sam@Example.com", "role": "sre"}).json()  # noqa: E731
    old, new = inv(), inv()
    preview = TestClient(app).post("/api/invitations/preview", json={"token": new["token"]}).json()
    assert preview["company"] == "Company A" and preview["email"] == "sam@example.com" and preview["signedInAs"] is None
    assert eve.post("/api/invitations/accept", json={"token": new["token"]}).status_code == 403  # another account
    sam = person(app, "sam")
    assert sam.post("/api/invitations/accept", json={"token": old["token"]}).status_code == 404  # replaced by the newer one
    assert sam.post("/api/invitations/accept", json={"token": "guess"}).status_code == 404
    assert sam.post("/api/invitations/decline", json={"token": new["token"]}).status_code == 200
    assert sam.post("/api/invitations/accept", json={"token": new["token"]}).status_code == 404  # used up
    late = inv()
    with psycopg.connect(test_db_url) as c:
        c.execute("update invitations set expires_at=now() - interval '1 minute' where id=%s", (late["id"],))
        assert not c.execute("select 1 from invitations where token_hash=%s", (late["token"],)).fetchone()  # only the hash is stored
    assert sam.post("/api/invitations/accept", json={"token": late["token"]}).status_code == 404
    assert sam.post("/api/invitations/accept", json={"token": inv()["token"]}).status_code == 200
    assert a.post("/api/orgs/invitations", json={"email": "sam@example.com", "role": "sre"}).status_code == 409
    assert "sam@example.com" in a.get("/api/orgs/workspace").text


def test_no_second_company_with_the_same_name(app):
    from concurrent.futures import ThreadPoolExecutor

    a, b = person(app, "ana", "FraudScope"), person(app, "bob")
    for name in ("FraudScope", " fraudscope ", "FRAUDSCOPE"):
        r = a.post("/api/orgs", json={"name": name})
        assert r.status_code == 409 and r.json()["code"] == "name_taken" and [c["id"] for c in r.json()["companies"]] == [a.org]
    assert b.post("/api/orgs", json={"name": "FraudScope"}).status_code == 201  # another person may use the name, and nobody learns that it exists
    with ThreadPoolExecutor(4) as pool:  # pressed several times at the same moment
        assert sorted(pool.map(lambda _: a.post("/api/orgs", json={"name": "Second"}).status_code, range(4))) == [201, 409, 409, 409]
    second = next(o for o in a.get("/api/auth/me").json()["orgs"] if o["name"] == "Second")
    here = {"x-aegis-org": second["id"]}
    assert a.patch("/api/orgs/current", json={"name": "fraudscope"}, headers=here).status_code == 409
    assert a.patch("/api/orgs/current", json={"name": "SECOND"}, headers=here).status_code == 200  # its own name, written differently


def test_the_list_of_companies_tells_them_apart(app, test_db_url):
    a = person(app, "ana", "FraudScope")
    with psycopg.connect(test_db_url) as c:
        c.execute("insert into live_checks (id,org_id,name,url,created_by) values (gen_random_uuid(),%s,'Shop','https://shop.example/','ana')", (a.org,))
    auth.forget_everyone()
    o, = a.get("/api/auth/me").json()["orgs"]
    assert o["site"] == "https://shop.example/" and o["created"]


def test_input_is_checked(app):
    a = person(app, "ana", "Company A")
    assert a.post("/api/orgs", json={"name": " "}).status_code == 400
    assert a.post("/api/orgs", content=b"nope").status_code == 400
    assert a.post("/api/orgs/invitations", json={"email": "bad", "role": "sre"}).status_code == 400
    assert a.post("/api/orgs/invitations", json={"email": "x@example.com", "role": "king"}).status_code == 400
    assert a.patch("/api/orgs/members/not-an-id", json={"role": "sre"}).status_code == 404
    assert a.patch("/api/orgs/current", json={"name": "Renamed"}).status_code == 200
    assert a.get("/api/auth/me").json()["org"]["name"] == "Renamed"


# ---------- upgrade of a database that already has data ----------

def test_old_data_moves_into_the_original_workspace(test_db_url, monkeypatch, tmp_path):
    import uuid
    from app import db

    with database(test_db_url, "aegis_old") as url:
        old = tmp_path / "old"
        old.mkdir()
        for f in db.MIGRATIONS.glob("00[1-6]*.sql"):
            (old / f.name).write_text(f.read_text(encoding="utf8"), encoding="utf8")
        with monkeypatch.context() as m:
            m.setattr(db, "MIGRATIONS", old)
            db.migrate(url)
        u = [str(uuid.uuid4()) for _ in range(3)]
        with psycopg.connect(url) as c:
            for n, who in enumerate(("Demo reviewer", "First", "Second")):
                c.execute("insert into users values (%s,%s,%s,'x',now() + make_interval(secs => %s))", (u[n], f"p{n}@example.com", who, n))
            c.execute("insert into incidents (id,title,time_window,alerts,source) values ('sub-1','t','w','[]','submitted'),('fx','t','w','[]','fixture')")
            for inc in ("sub-1", "fx"):
                c.execute("insert into investigations (id,incident_id,mode,redactions,tokens_approx,latency_ms,steps,hypotheses) values (gen_random_uuid(),%s,'x',0,0,0,'[]','[]')", (inc,))
                c.execute("insert into audit_log (id,incident_id,action,detail,actor) values (gen_random_uuid(),%s,'a','d','p')", (inc,))
            c.execute("insert into audit_log (id,action,detail,actor) values (gen_random_uuid(),'login','d','p')")
        assert db.migrate(url)[0] == "007_organizations.sql"
        with psycopg.connect(url) as c:
            org = tenancy.ORIGINAL_ORG
            assert [str(r[0]) for r in c.execute("select user_id from memberships where org_id=%s and role='owner'", (org,))] == [u[1]]
            assert [(r[0], str(r[1]) if r[1] else None) for r in c.execute("select id,org_id from incidents order by id")] == [("fx", None), ("sub-1", org)]
            assert c.execute("select count(*) from investigations where org_id=%s", (org,)).fetchone()[0] == 2
            assert c.execute("select action,org_id is null from audit_log order by action").fetchall() == [("a", False), ("a", False), ("login", True)]
            with pytest.raises(psycopg.errors.RaiseException):  # still append-only afterwards
                c.execute("delete from audit_log")
