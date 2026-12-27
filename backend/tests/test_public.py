"""Abuse controls of a public deployment (AEGIS_PUBLIC=1). Real PostgreSQL, Gemini replaced by a stub (no network)."""
import json

import pytest
from fastapi.testclient import TestClient

from app import config, gemini, guard


@pytest.fixture()
def pub(test_db_url, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.setenv("AEGIS_PUBLIC", "1")
    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "0")  # these tests cover the abuse controls on their own; login has its own tests
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    monkeypatch.setenv("AEGIS_GEMINI_DAILY_CAP", "2")
    monkeypatch.setenv("AEGIS_RATE_PER_MIN", "3")
    monkeypatch.setenv("AEGIS_GLOBAL_PER_MIN", "100")
    guard.limiter.reset()
    from app import main

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    calls = []

    def fake_gemini(prompt, key, model):
        calls.append(1)
        return gemini.GeminiReply(json.dumps([{"title": "t", "service": "paymentservice", "confidence": "low", "rationale": "r", "evidence": [{"id": "l1", "service": "paymentservice"}]}]), 5, 5)

    real = main.investigate
    monkeypatch.setattr(main, "investigate", lambda inc, on_step=None, allow_gemini=True: real(inc, on_step, gemini=fake_gemini, allow_gemini=allow_gemini))
    with TestClient(main.app) as c:
        c.calls = calls
        yield c
    guard.limiter.reset()


def run(c, ip="1.1.1.1"):
    return c.post("/api/investigate", json={"incidentId": "inc-checkout-latency"}, headers={"x-forwarded-for": ip})


def test_evaluation_run_is_disabled_publicly(pub):
    assert pub.post("/api/evaluate?fixtures=1").status_code == 403
    assert pub.get("/api/evaluate").status_code == 200  # reading stored results is fine


def test_per_visitor_rate_limit_with_retry_after(pub, monkeypatch):
    monkeypatch.setenv("AEGIS_GEMINI_DAILY_CAP", "1000")
    assert [run(pub).status_code for _ in range(3)] == [200, 200, 200]
    r = run(pub)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1 and "Too many" in r.json()["error"]
    assert run(pub, ip="2.2.2.2").status_code == 200  # another visitor is unaffected


def test_global_limit_holds_even_if_the_visitor_header_is_forged(pub, monkeypatch):
    monkeypatch.setenv("AEGIS_GLOBAL_PER_MIN", "4")
    monkeypatch.setenv("AEGIS_GEMINI_DAILY_CAP", "1000")
    codes = [run(pub, ip=f"9.9.9.{i}").status_code for i in range(6)]  # a new fake IP each time
    assert codes == [200, 200, 200, 200, 429, 429]


def test_daily_gemini_cap_falls_back_to_labelled_offline(pub, test_db_url, monkeypatch):
    import psycopg
    from psycopg.rows import dict_row
    from app import repo

    with psycopg.connect(test_db_url, row_factory=dict_row) as c:
        used = repo.gemini_attempts_today(c)  # other tests share this database
    monkeypatch.setenv("AEGIS_GEMINI_DAILY_CAP", str(used + 2))
    modes = [run(pub, ip=f"3.3.3.{i}").json() for i in range(3)]  # per-visitor limit never hit
    assert [m["mode"] for m in modes] == ["gemini", "gemini", "offline-heuristic"]
    assert "daily Gemini limit" in modes[2]["note"] and len(pub.calls) == 2
    assert modes[2]["hypotheses"]  # still useful, and not presented as a model result


def test_oversized_body_rejected(pub, monkeypatch):
    monkeypatch.setenv("AEGIS_MAX_BODY", "1000")
    r = pub.post("/api/incidents", content=b"x" * 5000, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_not_public_means_no_limits(test_db_url, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.delenv("AEGIS_PUBLIC", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from app import main

    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    with TestClient(main.app) as c:
        assert all(c.post("/api/investigate", json={"incidentId": "inc-checkout-latency"}).status_code == 200 for _ in range(10))


@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/signup", "/api/webhooks/alertmanager"])
def test_a_body_without_a_stated_length_is_limited_too(path):
    """A request sent in pieces has no Content-Length. The bytes themselves are counted, so it cannot fill the memory."""
    import asyncio

    from app.main import app
    given, sent = [], []

    async def receive():
        given.append(1)
        return {"type": "http.request", "body": b" " * 65536, "more_body": len(given) < 200}

    async def send(m):
        sent.append(m)

    asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": path, "raw_path": path.encode(), "query_string": b"", "scheme": "http",
                     "server": ("t", 80), "client": ("t", 1), "headers": [(b"content-type", b"application/json"), (b"transfer-encoding", b"chunked")]}, receive, send))
    assert len(given) <= 6 and sent[0]["status"] == (413 if "auth" in path else 404)  # the webhook is switched off here
