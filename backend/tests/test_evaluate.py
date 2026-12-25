import json

import pytest

from app import core, evaluate, gemini, repo
from app.investigate import investigate
from app.model_identity import APPROVED_MODEL, from_rest
from app.scoring import citation_validity, cost_per_incident, norm_service, rank_of, summarize


def test_scoring_helpers():
    assert norm_service("Product-Catalog") == "productcatalog" and norm_service("paymentservice") == "payment"
    assert rank_of(["checkout", "payment"], "paymentservice") == 2 and rank_of(["a"], "b") is None
    runs = [{"rank": 1, "ms": 100, "tokensIn": 1000, "tokensOut": 100}, {"rank": 3, "ms": 300, "tokensIn": 3000, "tokensOut": 300}, {"rank": None, "ms": 200, "error": "boom"}]
    s = summarize(runs)
    assert s["n"] == 3 and s["failed"] == 1 and abs(s["top1"] - 1 / 3) < 1e-9 and abs(s["top3"] - 2 / 3) < 1e-9 and s["medianMs"] == 200
    assert cost_per_incident(s, None, 1) is None and abs(cost_per_incident(s, 1.0, 2.0) - (2000 * 1 + 200 * 2) / 1e6) < 1e-12


def test_citation_validity_counts_refs_and_hypotheses():
    hl = [[{"evidence": [{"verified": True}, {"verified": False}]}, {"evidence": [{"verified": True}]}, {"evidence": []}]]
    c = citation_validity(hl)
    assert c == {"refs": 3, "verified": 2, "rate": 2 / 3, "hypotheses": 3, "fullyVerified": 1}
    assert citation_validity([])["rate"] is None


def test_empty_telemetry_makes_no_model_call(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    called = []
    inc = {"id": "x", "title": "t", "window": "w", "alerts": ["a"], "telemetry": []}
    r = investigate(inc, gemini=lambda *a, **k: called.append(1))
    assert r["mode"] == "no-data" and r["hypotheses"] == [] and not called and "No telemetry" in r["note"]


def test_partial_telemetry_is_disclosed_and_sent_to_model(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)
    inc = {"id": "x", "title": "t", "window": "w", "alerts": ["a"], "telemetry": [{"id": "l1", "kind": "log", "service": "pay", "ts": "0", "text": "ERROR x"}]}
    seen = {}

    def fake(prompt, key, model):
        seen["p"] = prompt
        return gemini.GeminiReply(json.dumps([{"title": "t", "service": "pay", "confidence": "low", "rationale": "r", "evidence": [{"id": "l1", "service": "pay"}]}]), 5, 5)

    r = investigate(inc, gemini=fake)
    assert "Partial telemetry" in r["note"] and "metric" in r["dataQuality"]["missing"] and "Partial telemetry" in seen["p"]


def test_eval_scores_misses_failures_and_reports_not_run(test_db_url, monkeypatch):
    monkeypatch.setattr("app.config.DATABASE_URL", test_db_url)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    from app import db

    with db.connect(test_db_url) as c:
        repo.seed_fixtures(c)
        c.execute("DELETE FROM incidents WHERE source = 'collected'")  # isolate from other tests' imports
        c.commit()

        def fake_inv(inc):
            real = investigate(inc, gemini=lambda p, k, m: gemini.GeminiReply(json.dumps([{"title": "t", "service": "wrongservice" if is_cart(inc) else "paymentservice", "confidence": "high", "rationale": "r", "evidence": [{"id": inc["telemetry"][0]["id"], "service": inc["telemetry"][0]["service"]}, {"id": "zz"}]}]), 10, 2, calls=[from_rest(APPROVED_MODEL, 200, 1, {"modelVersion": APPROVED_MODEL})]))
            return real

        is_cart = lambda inc: "cart" in inc["alerts"][0]  # noqa: E731  the engine gets a neutral id

        def fake_base(inc, key, model):
            if is_cart(inc):
                raise gemini.GeminiError("Gemini request failed (HTTP 429) after 3 retries", 429, 3)
            return {"services": ["frontend", "paymentservice"], "tokensIn": 500, "tokensOut": 20, "latencyMs": 50, "geminiCalls": [from_rest(APPROVED_MODEL, 200, 1, {"modelVersion": APPROVED_MODEL})]}

        monkeypatch.delenv("AEGIS_AGENT", raising=False)
        res = evaluate.run_eval(c, include_fixtures=True, investigate_fn=fake_inv, baseline_fn=fake_base)
        rid = evaluate.save_eval(c, res)
        c.commit()
        assert evaluate.latest_eval(c)["scored"] == 2 and rid
    rows = {r["faultId"]: r for r in res["rows"]}
    assert rows["fixture-checkout"]["aegisRank"] == 1 and rows["fixture-cart"]["aegisRank"] is None
    assert rows["fixture-checkout"]["baselineRank"] == 2 and rows["fixture-cart"]["baselineError"]
    assert res["aegis"]["summary"]["top1"] == 0.5 and res["baseline"]["summary"]["failed"] == 1 and res["baseline"]["summary"]["top3"] == 0.5
    assert 0 < res["aegis"]["citation"]["rate"] < 1  # one fabricated id per run
    assert len(res["notRun"]) == 12 - 0 and any("NOT evaluated" in n for n in res["notes"])  # none of F01..F12 was collected
    assert any("synthetic fixtures" in n for n in res["notes"])
    md = evaluate.to_markdown(res)
    assert "MISS" in md and "ERROR" in md and "Not evaluated" in md
    # The rule-based baseline runs on the same telemetry with no model and is reported alongside the others.
    assert res["rules"]["summary"]["n"] == 2 and all("rulesRank" in r for r in res["rows"])
    assert "Rule-based" in evaluate.to_markdown(res)
