"""Login, sessions, enforcement, audit identity and the platform-confidence data. Real PostgreSQL, Gemini unset (offline analyzer)."""
import psycopg
import pytest
from fastapi.testclient import TestClient

from app import auth, config, guard

PW = "correct horse battery"


@pytest.fixture()
def client(test_db_url, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "1")
    monkeypatch.delenv("AEGIS_PUBLIC", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    guard.limiter.reset()
    from app import main

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    with TestClient(main.app) as c:
        with psycopg.connect(test_db_url) as conn:  # the test database is shared: start every test without accounts
            conn.execute("delete from users")  # sessions go with them
            conn.commit()
        yield c
    guard.limiter.reset()


def signup(c, email="Ana@Example.com", pw=PW, name="Ana"):
    """Creates an account and, because every page needs one, a company for it."""
    r = c.post("/api/auth/signup", json={"email": email, "password": pw, "name": name})
    if r.status_code == 201:
        assert c.post("/api/orgs", json={"name": "Ana Ltd"}).status_code == 201
    return r


def test_signup_sets_httponly_cookie_and_me_works(client):
    r = signup(client)
    assert r.status_code == 201 and r.json()["user"]["email"] == "ana@example.com"
    cookie = r.headers["set-cookie"].lower()
    assert "aegis_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert PW not in r.text
    me = client.get("/api/auth/me").json()
    assert me["authRequired"] is True and me["user"]["name"] == "Ana"


def test_signup_validation_and_duplicates(client):
    assert signup(client, email="not-an-email").status_code == 400
    assert signup(client, pw="short").status_code == 400
    assert signup(client).status_code == 201
    assert signup(client, email="ANA@example.COM").status_code == 409  # case-insensitive duplicate


def test_passwords_are_stored_hashed_and_sessions_as_digests(client, test_db_url):
    signup(client)
    with psycopg.connect(test_db_url) as c:
        h = c.execute("select password_hash from users where email='ana@example.com'").fetchone()[0]
        token = client.cookies.get("aegis_session")
        stored = [r[0] for r in c.execute("select token_hash from sessions")]
    assert h.startswith("scrypt$") and PW not in h
    assert token and token not in stored and len(stored[0]) == 64


def test_login_wrong_password_and_unknown_email_look_the_same(client):
    signup(client)
    client.cookies.clear()
    a = client.post("/api/auth/login", json={"email": "ana@example.com", "password": "wrong-password-1"})
    b = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    ok = client.post("/api/auth/login", json={"email": "ANA@example.com", "password": PW})
    assert ok.status_code == 200 and client.get("/api/auth/me").json()["user"]["email"] == "ana@example.com"


def test_logout_really_ends_the_session(client):
    signup(client)
    token = client.cookies.get("aegis_session")
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.set("aegis_session", token)  # replay the old token
    assert client.get("/api/auth/me").json()["user"] is None
    assert client.get("/api/investigate").status_code == 401


def test_expired_session_is_rejected(client, test_db_url):
    signup(client)
    with psycopg.connect(test_db_url) as c:
        c.execute("update sessions set expires_at = now() - interval '1 minute'")
        c.commit()
    auth._seen.clear()  # the row was changed behind the server's back; the cache keeps the original expiry
    assert client.get("/api/investigate").status_code == 401


def test_api_requires_login_but_health_and_auth_are_open(client):
    assert client.get("/api/health").status_code == 200
    for method, path in [("get", "/api/investigate"), ("post", "/api/investigate"), ("post", "/api/incidents"),
                         ("get", "/api/decisions?incidentId=x"), ("post", "/api/decisions"), ("post", "/api/recovery"),
                         ("get", "/api/platform"), ("get", "/api/stats"), ("get", "/api/evaluate")]:
        r = getattr(client, method)(path)
        assert r.status_code == 401, path
    signup(client)
    assert client.get("/api/investigate").status_code == 200


def test_audit_records_who_acted(client):
    signup(client)
    client.post("/api/investigate", json={"incidentId": "inc-checkout-latency"})
    r = client.post("/api/decisions", json={"incidentId": "inc-checkout-latency", "action": "confirm", "title": "x"}).json()
    assert r["entry"]["actor"] == "ana@example.com"
    entries = client.get("/api/decisions?incidentId=inc-checkout-latency").json()["entries"]
    mine = entries[-2:]  # the shared test database may hold older entries from other tests; check the two this test just made
    assert [e["action"] for e in mine] == ["investigation_run", "confirm"]
    assert {e["actor"] for e in mine} == {"ana@example.com"}


def test_login_attempts_are_throttled_per_email(client):
    signup(client)
    client.cookies.clear()
    codes = [client.post("/api/auth/login", json={"email": "ana@example.com", "password": "wrong-password-1"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]


def login(c, ip, email="ana@example.com", pw=PW):
    return c.post("/api/auth/login", json={"email": email, "password": pw}, headers={"x-forwarded-for": ip}).status_code


def test_one_visitor_cannot_block_the_login_of_others(client):
    """Before, every refused attempt used up the limit that all visitors share: 60 attempts by one visitor, and nobody could sign in."""
    signup(client)
    client.cookies.clear()
    codes = [login(client, "6.6.6.6", f"q{n}@example.com") for n in range(200)]
    assert codes == [401] * 10 + [429] * 190
    assert login(client, "7.7.7.7") == 200
    assert login(client, "6.6.6.6") == 429  # the visitor's own limit still holds, also with the right password


def test_attempts_refused_for_one_account_do_not_block_other_accounts(client):
    signup(client)
    client.cookies.clear()
    codes = [login(client, f"6.6.6.{n}", "bob@example.com") for n in range(100)]
    assert codes == [401] * 5 + [429] * 95
    assert login(client, "7.7.7.7") == 200


def test_the_shared_login_limit_still_holds(client):
    """Many visitors, or one who invents addresses, still get at most 60 attempts per minute together. What is refused then costs a person none of their own attempts."""
    signup(client)
    client.cookies.clear()
    codes = [login(client, f"8.8.{n}.1", f"q{n}@example.com") for n in range(70)]
    assert codes == [401] * 60 + [429] * 10
    assert [login(client, "7.7.7.7") for _ in range(20)] == [429] * 20
    hits = guard.limiter._hits
    assert len(hits["login:global"]) == 60 and "login:7.7.7.7" not in hits and "login:email:ana@example.com" not in hits


def test_refused_sign_ups_do_not_block_others(client):
    codes = [client.post("/api/auth/signup", json={}, headers={"x-forwarded-for": "6.6.6.6"}).status_code for _ in range(60)]
    assert codes == [400] * 5 + [429] * 55
    assert signup(client).status_code == 201


def test_several_limits_count_an_attempt_together(monkeypatch):
    r = guard.RateLimiter()
    now = [1000.0]
    monkeypatch.setattr(guard.time, "monotonic", lambda: now[0])
    both = lambda who: r.check_all([(who, 2), ("all", 3)])
    assert [both("a"), both("a")] == [0, 0] and both("a") == 61 and len(r._hits["all"]) == 2
    assert both("b") == 0 and both("b") > 0 and len(r._hits["b"]) == 1
    now[0] += 60
    assert both("b") == 0 and len(r._hits["all"]) == 1


def test_at_most_the_limit_when_many_try_at_once():
    from concurrent.futures import ThreadPoolExecutor

    r = guard.RateLimiter()
    with ThreadPoolExecutor(16) as pool:
        got = list(pool.map(lambda n: r.check_all([(f"v{n % 40}", 10), ("all", 60)]), range(800)))
    assert got.count(0) == 60 and len(r._hits["all"]) == 60 and sum(len(q) for k, q in r._hits.items() if k != "all") == 60


def test_public_deployment_requires_login_unless_switched_off(monkeypatch):
    monkeypatch.delenv("AEGIS_REQUIRE_AUTH", raising=False)
    monkeypatch.delenv("AEGIS_PUBLIC", raising=False)
    assert auth.required() is False
    monkeypatch.setenv("AEGIS_PUBLIC", "1")
    assert auth.required() is True
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "0")
    assert auth.required() is False


def test_hashing_round_trip_and_salt():
    a, b = auth.hash_password(PW), auth.hash_password(PW)
    assert a != b and auth.verify_password(PW, a) and not auth.verify_password(PW + "x", a)
    assert not auth.verify_password(PW, "garbage")


def test_platform_confidence_follows_the_recorded_results(client):
    from app.platform_status import RECORDED_EVALUATIONS, accuracy_confidence

    signup(client)
    p = client.get("/api/platform").json()
    acc = p["accuracy"]
    expected = accuracy_confidence(RECORDED_EVALUATIONS)
    assert acc["level"] == expected["level"] and acc["scored"] == len(RECORDED_EVALUATIONS)
    # never claims more than the recorded numbers support
    top3 = sum(1 for r in RECORDED_EVALUATIONS if r["aegisRank"] and r["aegisRank"] <= 3) / max(len(RECORDED_EVALUATIONS), 1)
    assert (acc["level"] == "meets-target") == (acc["scored"] >= acc["minScenarios"] and top3 >= 0.75)
    assert p["headline"].startswith("Prototype:")
    areas = {a["area"]: a for a in p["assessments"]}
    assert areas["Finding the right cause"]["level"] == acc["level"]
    assert areas["Checked by outside engineers"]["level"] == "not-established"
    assert p["completion"]["percent"] <= 100 and set(p["levels"]) == {"verified", "tested", "partial", "not-established"}


def test_no_results_means_no_accuracy_claim():
    from app.platform_status import accuracy_confidence

    acc = accuracy_confidence([])
    assert acc["level"] == "not-established" and acc["scored"] == 0 and "withdrawn" in acc["detail"]


def test_accuracy_rule_thresholds():
    from app.platform_status import accuracy_confidence

    def rows(ranks):
        return [{"faultId": f"F{i}", "truth": "x", "aegis": [], "aegisRank": r, "baselineRank": None} for i, r in enumerate(ranks)]

    assert accuracy_confidence(rows([1, 1, 1, 1]))["level"] == "not-established"          # too few, however good
    assert accuracy_confidence(rows([None] * 5))["level"] == "low"
    assert accuracy_confidence(rows([1, 2, 3, None, None]))["level"] == "moderate"        # 60%
    assert accuracy_confidence(rows([1, 2, 3, 1, None]))["level"] == "meets-target"       # 80%


def test_platform_works_with_a_stored_evaluation_and_shows_no_answers(client, test_db_url):
    """A stored evaluation holds ranks but no correct answers (isolation.py). One stored before that rule still holds them, and must not show them."""
    import psycopg
    from psycopg.types.json import Jsonb

    from app import evaluate

    old = [{"incidentId": f"run-{n}", "faultId": f"ZZ-CANARY-{n}", "truth": "zz-canary", "aegis": ["zz-canary"], "aegisMode": mode, "aegisRank": rank, "baseline": ["zz-canary"], "baselineRank": base}
           for n, (mode, rank, base) in enumerate([("gemini", 1, 1), ("gemini", 3, None), ("gemini", None, 2), ("gemini", None, None), ("offline-heuristic", 2, None)])]
    results = {"at": "2026-12-25", "scored": 5, "model": "m", "rows": old, "notRun": [{"faultId": "F03", "type": "x", "rootCauseService": "zz-canary"}]}
    signup(client)
    recorded = client.get("/api/platform").json()["accuracy"]
    stored = []
    try:
        with psycopg.connect(test_db_url) as conn:
            for n, res in enumerate((results, evaluate.public_results(results)), 1):  # stored by an older version, and by this one
                stored.append(conn.execute("INSERT INTO eval_runs (id, model, scored, results, at) VALUES (gen_random_uuid(), 'm', 5, %s, now() + %s * interval '1 hour') RETURNING id", (Jsonb(res), n)).fetchone()[0])
                conn.commit()
                r = client.get("/api/platform")
                assert r.status_code == 200 and "zz-canary" not in r.text.lower()
                acc = r.json()["accuracy"]
                assert (acc["source"], acc["scored"], acc["top1"], acc["top3"], acc["baselineTop3"], acc["level"]) == ("this deployment's database", 5, 1, 3, 2, "moderate")
                assert [(x["faultId"], x["aegisRank"]) for x in acc["rows"]] == [("case-01", 1), ("case-02", 3), ("case-03", None), ("case-04", None), ("case-05", 2)]
                assert all(set(x) == {"faultId", "truth", "aegis", "aegisRank"} and isinstance(x["aegis"], list) and isinstance(x["truth"], str) for x in acc["rows"])  # the shape the dashboard draws
                assert "In case-05 the AI did not answer, so fixed rules did" in acc["detail"]
    finally:
        with psycopg.connect(test_db_url) as conn:
            conn.execute("DELETE FROM eval_runs WHERE id = ANY(%s)", (stored,))
    assert client.get("/api/platform").json()["accuracy"] == recorded  # without a stored evaluation nothing changes
