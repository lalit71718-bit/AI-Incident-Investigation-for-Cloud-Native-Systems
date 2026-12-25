"""The correct answers stay with the evaluator, and an answer counts only with a verified model. Every Gemini answer is a local fake: no network."""
import hashlib
import json
import logging

import httpx
import pytest
from test_model_identity import DOUBTFUL, GOOD, INC, KEY, Fake, adk, body, conn, env, tool_call  # noqa: F401  shared fakes and fixtures

from app import baseline, evaluate, isolation, known_benchmark as kb, model_identity as mi, repo
from app.investigate import investigate

M = mi.APPROVED_MODEL
CANARY = "zz-canary-answer"
MARKED = {  # the answer in every place where a careless import could leave it
    **INC, "id": f"run-{CANARY}", "title": CANARY, "note": f"Injected fault: {CANARY}", "source": "collected", "provenance": {"flag": CANARY},
    "groundTruth": {"faultId": "Z1", "type": CANARY, "rootCauseService": CANARY}, "expected": CANARY,
    "telemetry": [{**i, "groundTruth": CANARY, "label": CANARY} for i in INC["telemetry"]],
}


def free_of_answers(*things):
    for x in things:
        assert CANARY not in (x if isinstance(x, str) else json.dumps(x, default=str))


# ---------- the engine ----------
def test_engine_input_is_an_allowlist():
    x = isolation.engine_input(MARKED, "case-07")
    assert set(x) == {"id", "window", "alerts", "telemetry"} and x["id"] == "case-07" and x["telemetry"] == INC["telemetry"]
    free_of_answers(x)
    assert MARKED["groundTruth"]["rootCauseService"] == CANARY  # the caller's incident is not changed


def test_answer_reaches_no_request_step_log_or_result(caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    steps, f = [], Fake(body(DOUBTFUL), body(GOOD))
    r = investigate(MARKED, steps.append, gemini=f)
    b = baseline.baseline_raw(MARKED, KEY, M, gemini=f)
    fallback = investigate(MARKED, gemini=Fake(httpx.Response(400)))
    offline = investigate(MARKED, allow_gemini=False)
    assert len(f.posts) == 3 and fallback["failed"]
    free_of_answers(r, b, fallback, offline, steps, caplog.text, *[q.content.decode() for q in f.posts])
    sent = adk(monkeypatch, *[tool_call(n, "a") for n in ("list_service_calls", "list_changes", "query_logs", "query_metrics", "query_traces")], body())
    a = investigate(MARKED)
    assert a["mode"] == "gemini-adk" and a["toolCalls"] == 5 and len(sent) == 6
    free_of_answers(a, caplog.text, *[q.content.decode() for q in sent])


def test_isolation_changes_nothing_for_the_model():
    clean, marked = Fake(body(DOUBTFUL), body(GOOD)), Fake(body(DOUBTFUL), body(GOOD))
    a, b = investigate(INC, gemini=clean), investigate(MARKED, gemini=marked)
    assert [q.content for q in clean.posts] == [q.content for q in marked.posts] and a["hypotheses"] == b["hypotheses"]


# ---------- only a verified answer counts ----------
@pytest.mark.parametrize("records", [None, [], [mi.from_rest(M, 429, 1)], [mi.from_rest(M, 200, 1)], [mi.from_rest(M, 200, 1, {"modelVersion": 7})],
                                     [mi.from_rest(M, 200, 1, {"modelVersion": "gemini-2.5-flash"})], [mi.from_rest(M, 200, 1, {"modelVersion": M}), mi.from_rest(M, 200, 1)], [{"httpStatus": 200, "servedModel": None}]])
def test_missing_malformed_and_wrong_identity_never_counts(records):
    with pytest.raises(mi.ModelIdentityError, match="Benchmark stopped"):
        mi.answer_failure({"mode": "gemini", "context": {"geminiCalls": records}}, M)
    with pytest.raises(mi.ModelIdentityError):
        mi.require_verified(records, M)


def test_an_answer_without_any_record_stops_every_path(monkeypatch):
    from app import investigate as engine
    from app.gemini import GeminiReply

    bare = lambda *a: GeminiReply(json.dumps(GOOD), 5, 5)  # noqa: E731  an answer whose record got lost
    for call in (lambda g: investigate(INC, gemini=bare, on_call=g), lambda g: baseline.baseline_raw(INC, KEY, M, gemini=bare, on_call=g)):
        with pytest.raises(mi.ModelIdentityError, match="without a model identity record"):
            call(mi.IdentityGuard(M))
    monkeypatch.setattr(engine, "recording_model", lambda name, on_record: name)
    adk(monkeypatch, body())
    with pytest.raises(mi.ModelIdentityError, match="without a model identity record"):
        investigate(INC, on_call=mi.IdentityGuard(M))
    monkeypatch.delenv("AEGIS_AGENT")
    assert investigate(INC, gemini=bare)["mode"] == "gemini"  # the app itself still shows an engineer the answer


def test_unusable_simple_prompt_answer_keeps_its_record():
    with pytest.raises(ValueError) as e:
        baseline.baseline_raw(INC, KEY, M, gemini=Fake(body("words")), on_call=mi.IdentityGuard(M))
    assert e.value.calls[0]["servedModel"] == M


# ---------- the evaluation ----------
@pytest.fixture()
def one_case(monkeypatch):
    inc = {**MARKED, "groundTruth": {"faultId": "Z1", "type": "x", "rootCauseService": CANARY}}
    monkeypatch.setattr(evaluate, "scenarios", lambda c, f: [{"inc": inc, "faultId": f"Z-{CANARY}", "truth": CANARY}])


def test_reports_hold_no_answers_but_the_evaluator_gets_them(one_case, tmp_path):
    hit = [{**GOOD[0], "service": CANARY, "evidence": [{"id": "l1", "service": "pay"}]}]  # the model itself names the correct service
    answers = []
    res = evaluate.run_benchmark(None, client=Fake(body(["ok"]), body(hit), body([CANARY])).client, answers=answers)
    assert res["aegis"]["summary"]["top1"] == 1 and res["rows"][0]["aegisRank"] == 1 and res["rows"][0]["baselineRank"] == 1
    free_of_answers(res, evaluate.to_markdown(res))
    assert answers[0]["truth"] == CANARY and answers[0]["aegis"] == [CANARY]
    f = tmp_path / "answers.json"
    isolation.write_answer_report(str(f), answers)
    assert CANARY in f.read_text() and f.stat().st_mode & 0o077 == 0
    (tmp_path / ".git").mkdir()
    with pytest.raises(SystemExit):
        isolation.write_answer_report(str(tmp_path / "again.json"), answers)


def test_stopped_and_failed_runs_hold_no_answers(one_case):
    with pytest.raises(mi.ModelIdentityError) as e:
        evaluate.run_benchmark(None, client=Fake(body(["ok"]), body(served="gemini-2.5-flash")).client)
    free_of_answers(str(e.value), evaluate.stopped_report(e.value))
    res = evaluate.run_benchmark(None, client=Fake(body(["ok"]), httpx.Response(400)).client)
    free_of_answers(res, evaluate.to_markdown(res))
    assert "HTTP 400" in res["rows"][0]["aegisFailure"] and "HTTP 400" in res["rows"][0]["baselineError"]


def test_offline_answer_after_a_failed_request_is_not_a_hit(monkeypatch):
    top = investigate(INC, allow_gemini=False)["hypotheses"][0]["service"]
    monkeypatch.setattr(evaluate, "scenarios", lambda c, f: [{"inc": {**INC, "source": "collected"}, "faultId": "Z1", "truth": top}])
    res = evaluate.run_benchmark(None, client=Fake(body(["ok"]), httpx.Response(400)).client)
    assert res["aegis"]["summary"]["top3"] == 0 and res["aegis"]["modelFailures"] == 1 and res["rules"]["summary"]["top1"] == 1
    monkeypatch.delenv("GEMINI_API_KEY")
    assert evaluate.run_benchmark(None)["aegis"]["summary"]["top1"] == 1  # a run of the rules, labelled as one, still scores them


def test_older_results_are_shown_without_answers_and_not_rewritten(conn):  # noqa: F811
    from psycopg.types.json import Jsonb

    old = {"at": "2026-12-13", "scored": 1, "model": "gemini-2.5-flash", "rows": [{"incidentId": "run-f04", "faultId": "F04", "truth": CANARY, "aegis": [CANARY], "aegisMode": "gemini", "aegisRank": 1, "baseline": None, "baselineRank": None, "baselineError": None}],
           "notRun": [{"faultId": "F03", "type": "x", "rootCauseService": CANARY}]}
    conn.execute("INSERT INTO eval_runs (id, model, scored, results, at) VALUES (gen_random_uuid(), 'm', 1, %s, now() + interval '1 hour')", (Jsonb(old),))
    shown = evaluate.latest_eval(conn)
    free_of_answers(shown)
    assert shown["rows"] == [{"case": "case-01", "aegisMode": "gemini", "aegisRank": 1, "baselineRan": False, "baselineRank": None, "baselineError": None}] and shown["notRun"] == [{"faultId": "F03"}]
    assert conn.execute("SELECT results FROM eval_runs ORDER BY at DESC LIMIT 1").fetchone()["results"] == old
    conn.rollback()


def test_sample_notes_that_name_the_fault_stay_out_of_the_engine(conn):  # noqa: F811
    incs = [repo.get_incident(conn, None, i["id"]) for i in repo.list_incidents(conn, None)]
    assert any("Injected fault" in (i["note"] or "") for i in incs)
    assert all("Injected fault" not in json.dumps(isolation.engine_input(i)) for i in incs)


# ---------- the evidence itself ----------
def test_original_runs_fault_definitions_and_published_results_are_unchanged():
    names = kb.check_files(kb.REPO / "docs/benchmarks/original-runs.sha256", kb.REPO)
    assert sum(n.startswith("data/incidents/") for n in names) == 10 and "harness/faults.json" in names
