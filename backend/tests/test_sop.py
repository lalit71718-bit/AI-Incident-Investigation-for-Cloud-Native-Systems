import json
from pathlib import Path

import pytest

from app import agent, sop
from app.depmap import build_map
from app.gemini import GeminiError, GeminiReply
from app.investigate import investigate

FX = json.loads((Path(__file__).resolve().parents[1] / "app/fixtures.json").read_text(encoding="utf8"))[0]


def hyp(service, ref):
    return {"title": f"{service} fault", "service": service, "confidence": "high", "rationale": "r", "evidence": [{"id": ref, "service": service}]}


VICTIM, CAUSE = [hyp("checkoutservice", "l1")], [hyp("paymentservice", "l2")]


@pytest.fixture(autouse=True)
def with_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)


def scripted(*answers):
    prompts, left = [], list(answers)

    def fake(prompt, key, model):
        prompts.append(prompt)
        a = left.pop(0)
        if isinstance(a, Exception):
            raise a
        return GeminiReply(a if isinstance(a, str) else json.dumps(a), 100, 10)

    return fake, prompts


def test_seven_checks_in_fixed_order_and_findings_reach_the_model():
    fake, prompts = scripted(CAUSE)
    r = investigate(FX, gemini=fake)
    assert [s["id"] for s in r["sop"]] == ["alerts", "changes", "calls", "metrics", "traces", "logs", "verdict"]
    assert "The trouble goes as deep as paymentservice" in prompts[0] and "PAYMENT_GATEWAY_TIMEOUT_MS" in prompts[0]
    assert "sk_live" not in prompts[0] and "jane.doe" not in prompts[0] and FX["note"] not in prompts[0]
    assert len(prompts) == 1 and r["hypotheses"][0]["check"]["verdict"] == "fits" and r["reconsidered"] is None


def test_victim_answer_gets_one_second_look_and_the_change_is_disclosed():
    fake, prompts = scripted(VICTIM, CAUSE)
    r = investigate(FX, gemini=fake)
    assert len(prompts) == 2 and "A check objects" in prompts[1]
    assert r["hypotheses"][0]["service"] == "paymentservice" and "from checkoutservice to paymentservice" in r["reconsidered"]
    assert r["tokensIn"] == 200 and r["context"]["modelCalls"] == 2


def test_model_may_keep_its_answer_but_the_label_stays():
    fake, prompts = scripted(VICTIM, VICTIM)
    r = investigate(FX, gemini=fake)
    assert len(prompts) == 2 and r["hypotheses"][0]["check"]["verdict"] == "victim"
    assert "kept its first answer" in r["reconsidered"] and r["sop"][-1]["status"] == "warning"


@pytest.mark.parametrize("bad", [GeminiError("429", 429, 3), "not json", [], ["text"], [hyp("ghost", "zz9")]])
def test_first_answer_survives_a_useless_second_look(bad):
    fake, _ = scripted(VICTIM, bad)
    r = investigate(FX, gemini=fake)
    assert r["mode"] == "gemini" and r["hypotheses"][0]["service"] == "checkoutservice" and "no usable new answer" in r["reconsidered"]


def test_verdicts():
    def item(service, kind="log", text="ERROR x", **k):
        return {"id": f"{service}{kind}", "kind": kind, "service": service, "ts": "0", "text": text, **k}

    deps = [{"from": "a", "to": "b", "calls": 5, "errors": 2}, {"from": "a", "to": "c", "calls": 5, "errors": 0}]
    items = [item("a"), item("b"), item("c", text="INFO fine")]
    m = build_map(items, deps)
    assert [sop.judge(s, items, m)["verdict"] for s in ("a", "b", "c", "nowhere", "")] == ["victim", "fits", "no-signs", "no-signs", "no-signs"]
    own = [*items, item("a", "event", "limit changed")]
    assert sop.judge("a", own, build_map(own, deps))["verdict"] == "unclear"  # a change of its own: not dismissed as a victim
    assert sop.judge("a", items, build_map(items))["verdict"] == "unclear"  # calls not recorded


def test_agent_must_follow_the_order():
    counter = {}
    m = build_map(FX["telemetry"], FX["dependencies"])
    calls, changes, _, _, logs = agent.build_sop_tools(FX["telemetry"], counter, m)
    assert "call list_service_calls and list_changes first" in logs()["error"]
    assert calls()["deepest_trouble"] == ["paymentservice"]
    changes()
    assert logs(service="paymentservice")["items"] and counter["refused"] == 1


def test_saved_with_the_run_and_second_look_counts_towards_the_daily_cap(test_db_url):
    from app import db, repo, tenancy

    fake, _ = scripted(VICTIM, CAUSE)
    db.migrate(test_db_url)
    with db.connect(test_db_url) as c:
        repo.seed_fixtures(c)
        before = repo.gemini_attempts_today(c)
        iid = repo.save_investigation(c, tenancy.ORIGINAL_ORG, FX["id"], investigate(FX, gemini=fake))
        assert repo.gemini_attempts_today(c) == before + 2
        assert len(c.execute("SELECT sop FROM investigations WHERE id=%s", (iid,)).fetchone()["sop"]) == 7
    db.close_pools()


def test_alert_names_are_matched_whole():
    items = [{"id": s, "kind": "log", "service": s, "ts": "0", "text": "INFO"} for s in ("frontend", "frontend-web")]
    first = sop.run_checks(["frontend-web p95 latency > 1585ms"], items, build_map(items))[0]
    assert first["finding"] == "The alerts name frontend-web."
