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


# ---------- the scorer of the known faults, on an invented folder ----------
def sums(folder, names):
    return "".join(f"{hashlib.sha256((folder / n).read_bytes()).hexdigest()}  {n}\n" for n in names)


@pytest.fixture()
def bench(tmp_path):
    b, r = tmp_path / "bench", tmp_path / "repo"
    for d in (b / "known/runs", b / "known/proof", r / "data/incidents", r / "docs/benchmarks"):
        d.mkdir(parents=True)
    run = json.dumps(MARKED)
    proof = {"control": {"errors_per_min": {}, "op_mean_ms": {}}, "during": {"errors_per_min": {"pay": 3}, "op_mean_ms": {}}}
    (b / "known/runs/Z1.json").write_text(run), (b / "known/proof/Z1.json").write_text(json.dumps(proof)), (r / "data/incidents/run-z1.json").write_text(run)
    v = {"status": "valid", "group": "core", "why": CANARY}
    (b / "validity.json").write_text(json.dumps({"new": {"Z1": v}, "original": {"Z1": v}}))
    (b / "known.sha256").write_text(sums(b / "known", ["runs/Z1.json", "proof/Z1.json"])), (b / "validity.sha256").write_text(sums(b, ["validity.json"]) + "2026-12-25T12:23:28Z\n")
    (r / "docs/benchmarks/original-runs.sha256").write_text("# list\n" + sums(r, ["data/incidents/run-z1.json"]))
    return b, r


def score(bench, *answers, **kw):
    f = Fake(*answers)
    return f, kb.run(bench[0], repo=bench[1], gemini=True, client=f.client, **kw)


def test_scorer_checks_every_answer_and_hides_the_correct_ones(bench):
    answers = []
    f, res = score(bench, body(["ok"]), body(), answers=answers)
    assert len(f.gets) == 1 and len(f.posts) == 1 + 2 * 2  # preflight, then AEGIS and the simple prompt for two cases
    assert res["modelIdentity"]["status"] == "match" and all(r["failure"] is None and len(r["geminiCalls"]) == 2 for r in res["rows"])
    free_of_answers(res, *[q.content.decode() for q in f.posts])
    assert [a["truth"] for a in answers] == [CANARY] * 2


@pytest.mark.parametrize("served", ["gemini-2.5-flash", None, "", 7, M + "-001"])
def test_scorer_stops_on_wrong_missing_or_malformed_identity(bench, served):
    for before in ([], [body(["ok"])], [body(["ok"]), body()], [body(["ok"]), body(DOUBTFUL)]):  # preflight, first answer, simple prompt, second look
        f = Fake(*before, {**body(DOUBTFUL if len(before) == 1 else ["ok"]), "modelVersion": served})
        with pytest.raises(mi.ModelIdentityError) as e:
            kb.run(bench[0], repo=bench[1], gemini=True, client=f.client)
        assert len(f.posts) == len(before) + 1  # nothing is sent after the first unverified answer
        free_of_answers(str(e.value))


def test_scorer_has_no_other_model_to_fall_back_to(bench, monkeypatch):
    for model in (None, "gemini-2.5-flash"):
        monkeypatch.delenv("GEMINI_MODEL") if model is None else monkeypatch.setenv("GEMINI_MODEL", model)
        f = Fake(body(["ok"]))
        with pytest.raises(mi.ModelIdentityError, match="not the approved model"):
            kb.run(bench[0], repo=bench[1], gemini=True, client=f.client)
        assert not f.posts and not f.gets
    monkeypatch.setenv("GEMINI_MODEL", M)
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(mi.ModelIdentityError, match="API key"):
        kb.run(bench[0], repo=bench[1], gemini=True)


def test_scorer_failed_requests_are_misses_and_retries_are_recorded(bench, monkeypatch):
    monkeypatch.setattr("app.gemini.time.sleep", lambda s: None)
    _, res = score(bench, body(["ok"]), httpx.Response(403))
    assert all("HTTP 403" in r["failure"] and "HTTP 403" in r["rawError"] and r["rank"] is None and not r["rawRan"] for r in res["rows"])
    assert res["summary"]["new"]["valid"]["modelFailures"] == 1 and res["summary"]["new"]["valid"]["top3"] == 0
    from app import gemini

    waits = []
    real = gemini.call_gemini
    monkeypatch.setattr(kb, "call_gemini", lambda p, k, m, client=None: real(p, k, m, client=client, sleep=waits.append))
    _, res = score(bench, body(["ok"]), httpx.Response(429), httpx.Response(503), body())
    assert [c["httpStatus"] for c in res["rows"][0]["geminiCalls"]] == [429, 503, 200, 200] and len(waits) == 2
    assert [c["servedModel"] for c in res["rows"][0]["geminiCalls"]] == [None, None, M, M] and res["rows"][0]["failure"] is None


def test_scorer_refuses_changed_evidence_unlisted_and_heldout_runs(bench):
    b, r = bench
    p = b / "known/runs/Z1.json"
    was = p.read_text()
    p.write_text(was + " ")
    with pytest.raises(kb.EvidenceError, match="differs"):
        kb.run(b, repo=r)
    p.write_text(was)
    seal = (b / "validity.sha256").read_text()
    for broken in ("", "nonsense  validity.json\n"):
        (b / "validity.sha256").write_text(broken)
        with pytest.raises(kb.EvidenceError, match="checksum"):
            kb.run(b, repo=r)
    (b / "validity.sha256").write_text(seal)
    (b / "known/runs/Z2.json").write_text(was)
    with pytest.raises(kb.EvidenceError, match="not in the checksum list"):
        kb.run(b, repo=r)
    (b / "known/runs/Z2.json").write_text(json.dumps({**MARKED, "groundTruth": {"faultId": "H01", "rootCauseService": CANARY}}))
    with pytest.raises(kb.EvidenceError, match="held-out") as e:
        kb.run(b, repo=r)
    free_of_answers(str(e.value))


def test_scorer_command_line(bench, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(kb, "REPO", bench[1]), monkeypatch.setattr(kb.load_cases, "__defaults__", (bench[1],)), monkeypatch.setattr(kb.run, "__kwdefaults__", {**kb.run.__kwdefaults__, "repo": bench[1]})
    out, key = tmp_path / "o.json", tmp_path / "k.json"
    kb.main(["--bench", str(bench[0]), "--out", str(out), "--answer-report", str(key)])
    assert json.loads(out.read_text())["model"] is None and CANARY in key.read_text()
    free_of_answers(out.read_text(), capsys.readouterr().out)
    with pytest.raises(SystemExit, match="never overwritten"):
        kb.main(["--bench", str(bench[0]), "--out", str(out)])
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    with pytest.raises(SystemExit):
        kb.main(["--bench", str(bench[0]), "--out", str(tmp_path / "stopped.json"), "--gemini"])
    stopped = json.loads((tmp_path / "stopped.json").read_text())
    assert stopped["status"] == "INCOMPLETE" and "gemini-2.5-flash" in stopped["reason"] and "summary" not in stopped


# ---------- the evidence itself ----------
def test_original_runs_fault_definitions_and_published_results_are_unchanged():
    names = kb.check_files(kb.REPO / "docs/benchmarks/original-runs.sha256", kb.REPO)
    assert sum(n.startswith("data/incidents/") for n in names) == 10 and "harness/faults.json" in names
