"""How the rules behave on invented incidents (synthetic.py). This is not accuracy on real faults. No network: Gemini is a local fake."""
import json
import time

import pytest
from synthetic import CASES, HARDER, UNSEEN, UNSEEN_2, _build, answer, calls, incident, p95

from app import sop
from app.core import finalize, merge_same_service, offline_hypotheses
from app.depmap import build_map, trouble
from app.gemini import GeminiReply
from app.investigate import NO_GUESS, investigate

KNOWN_GAPS: set[str] = set()  # names of incidents that the rules still get wrong
ALL = [*CASES, *HARDER, *UNSEEN, *UNSEEN_2]
HEALTHY, FAULTY = incident(CASES[0]), incident(CASES[11])


def find(name):
    return incident(next(c for c in ALL if c[0] == name))


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)


def fake(*answers):
    left, prompts = list(answers), []

    def ask(prompt, key, model):
        prompts.append(prompt)
        return GeminiReply(json.dumps(left.pop(0)))

    ask.prompts = prompts
    return ask


def guess(service, ref="m1", confidence="high"):
    return {"title": f"{service} fault", "service": service, "confidence": confidence, "rationale": "r", "evidence": [{"id": ref, "service": service}]}


@pytest.mark.parametrize("case", [pytest.param(c, id=c[0], marks=pytest.mark.xfail(strict=True, reason="known gap") if c[0] in KNOWN_GAPS else ()) for c in ALL])
def test_offline_rules(case):
    r = investigate(incident(case), allow_gemini=False)
    assert answer(r) == case[1]
    assert r["outcome"] == (case[1] if case[1] in ("no-fault", "insufficient") else "diagnosis") and r["outcomeReason"]
    for h in r["hypotheses"]:
        assert h["evidence"] and all(e["verified"] for e in h["evidence"])


def test_names_are_unique_and_every_kind_of_answer_is_covered():
    assert len({c[0] for c in ALL}) == len(ALL) == 53 and KNOWN_GAPS <= {c[0] for c in ALL}


# ---------- the same outcomes with a model ----------
def test_model_is_told_that_it_need_not_guess_and_may_name_nothing():
    ask = fake([])
    r = investigate(HEALTHY, gemini=ask)
    assert NO_GUESS in ask.prompts[0] and len(ask.prompts) == 1
    assert (r["mode"], r["hypotheses"], r["outcome"]) == ("gemini", [], "no-fault") and "does not prove" in r["outcomeReason"]
    assert r["context"]["outcome"] == "no-fault"  # saved with the run


def test_model_can_withdraw_a_guess_about_a_healthy_system():
    ask = fake([guess("shop")], [])
    r = investigate(HEALTHY, gemini=ask)
    assert len(ask.prompts) == 2 and r["hypotheses"] == [] and "withdrew" in r["reconsidered"] and r["outcome"] == "no-fault"


def test_a_guess_that_stays_is_shown_without_confidence():
    r = investigate(HEALTHY, gemini=fake([guess("shop")], [guess("shop")]))
    assert [(h["service"], h["confidence"]) for h in r["hypotheses"]] == [("shop", "low")] and r["outcome"] == "no-fault"


def test_an_empty_answer_never_hides_signs_of_trouble():
    r = investigate(FAULTY, gemini=fake([]))
    assert r["outcome"] == "insufficient" and "rates" in r["outcomeReason"]
    r = investigate(FAULTY, gemini=fake([guess("nowhere", "x")], []))  # the first answer is kept, as before
    assert r["hypotheses"] and r["outcome"] == "diagnosis"


def test_a_real_answer_keeps_its_confidence():
    r = investigate(FAULTY, gemini=fake([guess("rates", "e2")]))
    assert r["hypotheses"][0]["confidence"] == "high" and r["outcome"] == "diagnosis"


def test_no_telemetry_is_insufficient_and_asks_no_model():
    ask = fake()
    assert investigate(find("too little: nothing collected"), gemini=ask)["outcome"] == "insufficient" and not ask.prompts


def test_without_normal_values_the_reason_says_so():
    items = [{**i, "text": i["text"].split(" (normal")[0]} for i in HEALTHY["telemetry"]]
    o = sop.outcome([], items, build_map(items))
    assert o["outcome"] == "no-fault" and "only fixed limits" in o["outcomeReason"]


# ---------- single signs ----------
@pytest.mark.parametrize(("kind", "text", "value", "sign"), [
    ("event", "container restarted, reason: OOMKilled", None, "out of memory"), ("event", "exited with code 137", None, "crash or restart"),
    ("event", "deployed version 4", None, None), ("event", "rolling restart finished", None, None), ("event", "exited with code 0", None, None),
    ("log", "INFO out of retries: 0, timeout 30 s", None, None), ("log", "ERROR retry failed", None, "error log"), ("log", "WARN request timed out", None, "error log"),
    ("log", "ERROR retried, but only part succeeded", None, "error log"),
    ("metric", "p95_latency_ms (normal: 4)", 120, "latency above normal"), ("metric", "p95_latency_ms (normal: 4)", 40, None), ("metric", "p95_latency_ms (normal: 4000)", 5000, None),
    ("metric", "memory_percent (normal: 87)", 88, None), ("metric", "memory_percent (normal: 87)", 97, "resource nearly full"), ("metric", "disk_percent", 97, "resource nearly full"),
    ("metric", "restart_count (normal: 2)", 2, None), ("metric", "queue_length (normal: 3)", 9000, "value far above normal"), ("metric", "queue_length", 9000, None),
    ("metric", "requests_per_s (normal: 200)", 0, "traffic far below normal"), ("metric", "requests_per_s (normal: 200)", 60, None), ("metric", "requests_per_s (normal: 0.2)", 0, None),
    ("metric", "failed_requests_per_s (normal: 40)", 0, None), ("metric", "requests_per_s", 0, None),
    ("metric", "p95_latency_ms (normal: 200)", 380, "latency above normal"), ("metric", "p95_latency_ms (normal: 200)", 290, None), ("metric", "p95_latency_ms (normal: 900)", 1300, None),
    ("span", "GET /x 404 [error]", 3, None), ("span", "GET /x 500 [error]", 3, "failed request"),
])
def test_single_signs(kind, text, value, sign):
    assert trouble({"id": "1", "kind": kind, "service": "a", "ts": "", "text": text, **({} if value is None else {"value": value})}) == sign


def test_a_slow_request_is_judged_by_what_the_service_normally_needs():
    span = {"id": "1", "kind": "span", "service": "a", "ts": "", "text": "GET /report", "value": 3900}
    assert trouble(span) == "slow request" and trouble(span, 4000) is None and trouble(span, 100) == "slow request"


def test_a_crash_is_not_reported_as_a_change_and_a_change_is():
    node = lambda case: {n["service"]: n for n in build_map(find(case)["telemetry"])["nodes"]}  # noqa: E731
    assert node("cause: out of memory, the caller is louder")["rates"]["changed"] is False
    assert node("cause: a change with errors on the same service")["tax"]["changed"] is True


def test_many_troubled_services_that_call_each_other_are_ranked_quickly():
    layers = [[f"l{a}s{b}" for b in range(5)] for a in range(8)]
    rows = _build([p95(s, 10, 900) for layer in layers for s in layer])
    chain = calls(*[(x, y, 9, 0, 900) for a, b in zip(layers, layers[1:]) for x in a for y in b])
    t0 = time.monotonic()
    named = [h["service"] for h in offline_hypotheses(rows, build_map(rows, chain))]
    assert time.monotonic() - t0 < 3 and all(n.startswith("l7") for n in named)


def test_services_that_call_each_other_in_a_circle_end():
    rows = _build([p95(s, 10, 900) for s in "abc"])
    assert len(offline_hypotheses(rows, build_map(rows, calls(("a", "b", 9, 0, 900), ("b", "c", 9, 0, 900), ("c", "a", 9, 0, 900))))) == 3


# ---------- weak points found in the small test with Gemini ----------
def test_model_is_told_which_service_an_error_line_is_about():
    ask = fake([guess("stock", "m3")])
    investigate(find("harder, cause: only the caller complains, calls not measured"), gemini=ask)
    assert "on shop. 3 of them on shop are about failed calls to stock, which points to stock rather than shop. [l" in ask.prompts[0]


@pytest.mark.parametrize("line", ["ERROR cannot open file", "ERROR calling shop failed", "ERROR calling nobody failed", "INFO calling stock"])
def test_no_other_service_is_blamed_without_a_failed_call_to_one_in_the_data(line):
    items = _build([("log", "shop", line), ("log", "shop", "ERROR other"), ("log", "stock", "INFO ok")])
    finding = sop.run_checks([], items, build_map(items))[-1]["finding"]
    assert "look wrong, on shop." in finding and "points to" not in finding


def test_answers_for_one_service_become_one_and_lose_nothing():
    r = investigate(FAULTY, gemini=fake([guess("rates", "e2"), guess("shop", "l3"), {**guess("ratesservice", "e2"), "title": "Too little memory", "evidence": [{"id": "e2", "service": "rates"}]}]))
    assert [h["service"] for h in r["hypotheses"]] == ["rates", "shop"]
    first = r["hypotheses"][0]
    assert first["confidence"] == "high" and first["status"] == "confirmed-by-verifier" and len(first["evidence"]) == 1 and "Too little memory" in first["rationale"]


def test_merging_does_not_hide_an_invented_citation():
    r = investigate(FAULTY, gemini=fake([guess("rates", "e2"), guess("rates", "x99")]))
    [h] = r["hypotheses"]
    assert (h["status"], h["confidence"]) == ("hypothesis", "low") and [e["verified"] for e in h["evidence"]] == [True, False]


def test_answers_without_a_service_are_not_merged():
    assert len(merge_same_service(finalize([{"title": "a"}, {"title": "b"}], []))) == 2
