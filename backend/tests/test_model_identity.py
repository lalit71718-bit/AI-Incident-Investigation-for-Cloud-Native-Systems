"""Model identity, token accounting, preflight and the benchmark stop rule. Every Gemini answer is a local fake: no network."""
import json
from importlib.metadata import version

import httpx
import pytest

from app import agent, baseline, config, evaluate, gemini, model_identity as mi, repo
from app.gemini import GeminiError, call_gemini
from app.investigate import investigate

KEY = "test-key-that-must-never-appear"
INC = {
    "id": "t", "title": "t", "window": "w", "alerts": ["pay slow"],
    "telemetry": [
        {"id": "l1", "kind": "log", "service": "pay", "ts": "10:00:00", "text": "ERROR timeout"},
        {"id": "s1", "kind": "span", "service": "pay", "ts": "10:00:00", "text": "Charge", "value": 2800},
        {"id": "m1", "kind": "metric", "service": "cart", "ts": "10:00:00", "text": "cpu_percent", "value": 20},
        {"id": "e1", "kind": "event", "service": "pay", "ts": "09:00:00", "text": "config changed"},
    ],
}
GOOD = [{"title": "pay slow", "service": "pay", "confidence": "high", "rationale": "r", "evidence": [{"id": "l1", "service": "pay"}]}]
DOUBTFUL = [{"title": "x", "service": "nowhere", "confidence": "low", "rationale": "r", "evidence": []}]  # check 7 objects, so a second look follows


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setenv("GEMINI_MODEL", mi.APPROVED_MODEL)
    for k in ("AEGIS_AGENT", "GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE", "GOOGLE_GEMINI_BASE_URL"):
        monkeypatch.delenv(k, raising=False)


def body(answer=GOOD, served=mi.APPROVED_MODEL, rid="resp-1", thinking=30, **extra):
    d = {"candidates": [{"content": {"role": "model", "parts": [{"text": answer if isinstance(answer, str) else json.dumps(answer)}]}, "finishReason": "STOP"}],
         "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": thinking, "totalTokenCount": 120 + (thinking or 0), "serviceTier": "standard"},
         "modelVersion": served, "responseId": rid, "modelStatus": {"modelStage": "STABLE"}, **extra}
    if thinking is None:
        del d["usageMetadata"]["thoughtsTokenCount"]
    return {k: v for k, v in d.items() if v is not None}


class Fake:
    """A pretend Google: answers POSTs from a list (the last one repeats) and model look-ups with a fixed description."""

    def __init__(self, *answers, methods=("generateContent",), get_status=200):
        self.answers, self.posts, self.gets, self.methods, self.get_status = list(answers), [], [], list(methods), get_status
        self.client = httpx.Client(transport=httpx.MockTransport(self.handle))

    def handle(self, req):
        if req.method == "GET":
            self.gets.append(str(req.url))
            return httpx.Response(self.get_status, json={"name": "models/x", "supportedGenerationMethods": self.methods})
        self.posts.append(req)
        a = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, httpx.Response) else httpx.Response(200, json=a)

    def __call__(self, prompt, key, model):
        return call_gemini(prompt, key, model, client=self.client, sleep=lambda s: None)


# ---------- what is captured ----------
def test_every_field_is_captured_from_a_full_response():
    r = Fake(body())("p", KEY, mi.APPROVED_MODEL).calls
    assert len(r) == 1 and isinstance(r[0].pop("latencyMs"), int)
    assert r[0] == {
        "requestedModel": "gemini-3.5-flash-lite", "servedModel": "gemini-3.5-flash-lite", "modelVersion": "gemini-3.5-flash-lite", "responseId": "resp-1",
        "serviceTier": "standard", "serviceTierSource": "response body", "modelStage": "STABLE", "httpStatus": 200, "identity": "match", "unavailable": [],
        "tokens": {"input": 100, "output": 20, "thinking": 30, "total": 150, "cached": None, "toolPrompt": None},
    }


def test_missing_fields_are_unavailable_never_guessed_or_zero():
    r = Fake({"candidates": [{"content": {"parts": [{"text": "[]"}]}}]})("p", KEY, "m").calls[0]
    assert r["servedModel"] is None and r["modelVersion"] is None and r["identity"] == "unavailable" and set(r["tokens"].values()) == {None}
    assert r["unavailable"] == ["servedModel", "modelVersion", "responseId", "serviceTier", "tokens.input", "tokens.output", "tokens.thinking", "tokens.total"]


@pytest.mark.parametrize("bad", [{"modelVersion": ""}, {"modelVersion": 7}, {"modelVersion": "models/"}, {"modelVersion": None}, {"usageMetadata": "x", "modelStatus": []}])
def test_malformed_metadata_is_unavailable_and_does_not_break_the_answer(bad):
    data = {**body(), **bad}
    r = Fake(data)("p", KEY, "m")
    assert r.text and ("servedModel" in r.calls[0]["unavailable"] or r.calls[0]["tokens"]["input"] is None)


def test_reported_zero_stays_zero_and_differs_from_missing():
    zero, missing = (Fake(body(thinking=t))("p", KEY, "m").calls[0] for t in (0, None))
    assert zero["tokens"]["thinking"] == 0 and "tokens.thinking" not in zero["unavailable"]
    assert missing["tokens"]["thinking"] is None and "tokens.thinking" in missing["unavailable"]


def test_service_tier_falls_back_to_the_header_and_names_prefix_is_ignored():
    d = body(served="models/gemini-3.5-flash-lite")
    del d["usageMetadata"]["serviceTier"]
    r = Fake(httpx.Response(200, json=d, headers={"x-gemini-service-tier": "flex"}))("p", KEY, mi.APPROVED_MODEL).calls[0]
    assert (r["serviceTier"], r["serviceTierSource"]) == ("flex", "response header")
    assert r["identity"] == "match" and r["modelVersion"] == "models/gemini-3.5-flash-lite"


@pytest.mark.parametrize("served", ["gemini-3.5-flash-lite-001", "gemini-3.5-flash", "Gemini-3.5-Flash-Lite"])
def test_identity_needs_the_exact_name(served):
    assert Fake(body(served=served))("p", KEY, mi.APPROVED_MODEL).calls[0]["identity"] == "mismatch"


def test_retries_and_failures_keep_one_record_per_request():
    r = Fake(httpx.Response(429), httpx.ConnectError("x"), body())("p", KEY, "m").calls
    assert [c["httpStatus"] for c in r] == [429, 0, 200] and r[0]["servedModel"] is None and r[2]["responseId"] == "resp-1"
    with pytest.raises(GeminiError) as e:
        Fake(httpx.Response(503))("p", KEY, "m")
    assert [c["httpStatus"] for c in e.value.calls] == [503] * 4
    with pytest.raises(GeminiError) as e:  # an empty answer still used tokens and names its model
        Fake(body(candidates=[]))("p", KEY, "m")
    assert e.value.calls[0]["tokens"]["total"] == 150 and e.value.calls[0]["servedModel"]
    with pytest.raises(ValueError) as e:
        Fake(httpx.Response(200, text="not json"))("p", KEY, "m")
    assert e.value.calls[0]["identity"] == "unavailable"


# ---------- the normal path ----------
def test_investigation_keeps_a_record_per_call_and_totals():
    r = investigate(INC, gemini=Fake(body(DOUBTFUL, rid="a"), body(GOOD, rid="b", thinking=70)))
    calls = r["context"]["geminiCalls"]
    assert [(c["purpose"], c["responseId"]) for c in calls] == [("first-answer", "a"), ("second-look", "b")]
    assert r["tokenUsage"] == {"input": 200, "output": 40, "thinking": 100, "total": 340}
    assert r["modelIdentity"] == {"status": "match", "requested": ["gemini-3.5-flash-lite"], "served": ["gemini-3.5-flash-lite"]}
    assert r["tokensIn"] == 200 and r["tokensOut"] == 40 and r["context"]["modelCalls"] == 2  # the older fields keep their meaning


def test_a_total_is_unavailable_when_one_answer_did_not_report_it():
    r = investigate(INC, gemini=Fake(body(DOUBTFUL), body(GOOD, thinking=None)))
    assert r["tokenUsage"]["thinking"] is None and r["tokenUsage"]["input"] == 200


def test_app_shows_the_answer_of_another_model_but_records_it():
    r = investigate(INC, gemini=Fake(body(served="gemini-9-other")))
    assert r["mode"] == "gemini" and r["hypotheses"][0]["service"] == "pay"
    assert r["modelIdentity"]["status"] == "mismatch" and r["modelIdentity"]["served"] == ["gemini-9-other"]


def test_fallback_is_unchanged_and_keeps_the_failed_calls(monkeypatch):
    r = investigate(INC, gemini=Fake(httpx.Response(429)))
    assert r["mode"] == "offline-heuristic" and r["failed"] and r["retries"] == 3 and [c["httpStatus"] for c in r["context"]["geminiCalls"]] == [429] * 4
    monkeypatch.delenv("GEMINI_API_KEY")
    off = investigate(INC)
    assert "geminiCalls" not in off["context"] and "modelIdentity" not in off and off["hypotheses"] == r["hypotheses"]


# ---------- the agent path: the real ADK and Google libraries on a fake network ----------
def adk(monkeypatch, *answers):
    from google.adk.models import google_llm
    from google.genai import Client, types

    monkeypatch.setenv("AEGIS_AGENT", "adk")
    left, sent = list(answers), []

    def handle(req):
        sent.append(req)
        a = left.pop(0)
        return a if isinstance(a, httpx.Response) else httpx.Response(200, json=a, headers={"x-gemini-service-tier": "standard"})

    monkeypatch.setattr(google_llm, "Client", lambda http_options: Client(http_options=types.HttpOptions(headers=http_options.headers, async_client_args={"transport": httpx.MockTransport(handle)})))
    return sent


def tool_call(name, rid):
    d = body(rid=rid)
    d["candidates"][0]["content"]["parts"] = [{"functionCall": {"name": name, "args": {}}, "thoughtSignature": "c2ln"}]
    return d


def test_library_version_is_the_tested_one():
    assert version("google-genai") == "1.75.0" and version("google-adk") == "1.3.0"


def test_agent_path_records_every_step(monkeypatch):
    sent = adk(monkeypatch, tool_call("list_service_calls", "a"), tool_call("list_changes", "b"), body(rid="c"))
    r = investigate(INC)
    calls = r["context"]["geminiCalls"]
    assert r["mode"] == "gemini-adk" and r["toolCalls"] == 2 and len(sent) == 3
    assert [(c["purpose"], c["responseId"], c["servedModel"], c["identity"]) for c in calls] == [("agent-step", i, "gemini-3.5-flash-lite", "match") for i in "abc"]
    assert all(c["serviceTier"] == "standard" and c["serviceTierSource"] == "response header" and c["modelStage"] == "STABLE" and c["latencyMs"] >= 0 for c in calls)
    assert r["tokenUsage"] == {"input": 300, "output": 60, "thinking": 90, "total": 450} and r["tokensIn"] == 300
    assert all(str(q.url).startswith("https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent") for q in sent)
    assert "c2ln" in sent[2].content.decode()  # the model's thought signature is sent back, as Google requires for several steps


def test_agent_wrapper_sends_exactly_what_adk_sends_without_it(monkeypatch):
    seen = []
    for model in (None, agent.adk_model_name(mi.APPROVED_MODEL)):
        sent = adk(monkeypatch, tool_call("list_service_calls", "a"), body(rid="b"))
        investigate(INC, model_override=model)
        seen.append([(str(q.url), q.content) for q in sent])
    assert len(seen[0]) == 2 and seen[0] == seen[1]


def test_agent_path_missing_metadata_and_api_errors(monkeypatch):
    adk(monkeypatch, httpx.Response(200, json={"candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(GOOD)}]}}]}))
    r = investigate(INC)
    assert r["mode"] == "gemini-adk" and len(r["context"]["geminiCalls"][0]["unavailable"]) == 8 and r["modelIdentity"]["status"] == "unavailable"
    adk(monkeypatch, httpx.Response(429, json={"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}))
    r = investigate(INC)
    assert r["mode"] == "offline-heuristic" and r["failed"] and [c["httpStatus"] for c in r["context"]["geminiCalls"]] == [429]


def test_agent_path_stops_a_benchmark(monkeypatch):
    sent = adk(monkeypatch, tool_call("list_service_calls", "a"), {**body(rid="b"), "modelVersion": "gemini-9-other"}, body())
    with pytest.raises(mi.ModelIdentityError, match="gemini-9-other"):
        investigate(INC, on_call=mi.IdentityGuard(mi.APPROVED_MODEL))
    assert len(sent) == 2


# ---------- the stop rule ----------
@pytest.mark.parametrize("served,word", [("gemini-9-other", "gemini-9-other"), (None, "unavailable")])
def test_guard_stops_first_answer_second_look_and_simple_prompt(served, word):
    for answers, expected_posts in (([body(served=served)], 1), ([body(DOUBTFUL), body(served=served)], 2)):
        f = Fake(*answers)
        with pytest.raises(mi.ModelIdentityError, match=word):
            investigate(INC, gemini=f, on_call=mi.IdentityGuard(mi.APPROVED_MODEL))
        assert len(f.posts) == expected_posts  # nothing is sent after the mismatch
    with pytest.raises(mi.ModelIdentityError, match=word):
        baseline.baseline_raw(INC, KEY, mi.APPROVED_MODEL, gemini=Fake(body(served=served)), on_call=mi.IdentityGuard(mi.APPROVED_MODEL))


def test_guard_leaves_ordinary_failures_alone():
    r = investigate(INC, gemini=Fake(httpx.Response(429)), on_call=mi.IdentityGuard(mi.APPROVED_MODEL))
    assert r["failed"]  # counted as a model failure, not as a wrong model


# ---------- preflight ----------
def failed(p):
    return [c["name"] for c in p["checks"] if not c["ok"]]


def test_preflight_passes_with_one_tiny_request():
    f = Fake(body(["ok"]))
    p = mi.preflight(KEY, mi.APPROVED_MODEL, client=f.client, env={})
    assert p["ok"] and not failed(p) and len(f.gets) == len(f.posts) == 1 and p["record"]["purpose"] == "preflight"
    assert json.loads(f.posts[0].content)["generationConfig"] == {"responseMimeType": "application/json", "temperature": 0.1}  # same settings as a real request


@pytest.mark.parametrize("key,model,env,name", [
    (None, mi.APPROVED_MODEL, {}, "API key"),
    (KEY, "gemini-2.5-flash", {}, "Requested model"),
    (KEY, mi.APPROVED_MODEL, {"GOOGLE_GENAI_USE_VERTEXAI": "True"}, "Gemini Developer API"),
    (KEY, mi.APPROVED_MODEL, {"GOOGLE_GENAI_USE_ENTERPRISE": "1"}, "Gemini Developer API"),
    (KEY, mi.APPROVED_MODEL, {"GOOGLE_GEMINI_BASE_URL": "https://elsewhere.example"}, "Gemini Developer API"),
    (KEY, mi.APPROVED_MODEL, {"GOOGLE_API_KEY": "another"}, "One key"),
])
def test_preflight_wrong_settings_cost_no_request(key, model, env, name):
    f = Fake(body(["ok"]))
    p = mi.preflight(key, model, client=f.client, env=env)
    assert not p["ok"] and failed(p) == [name] and not f.gets and not f.posts


def test_preflight_api_model_and_json_failures():
    for f, names, posts in (
        (Fake(body(["ok"]), get_status=403), ["API access"], 0), (Fake(body(["ok"]), methods=["embedContent"]), ["API access"], 0),
        (Fake(httpx.Response(400)), ["Test request"], 1), (Fake(body(["ok"], served="gemini-9-other")), ["Served model"], 1),
        (Fake(body(["ok"], served=None)), ["Served model"], 1), (Fake(body("plain words")), ["JSON answer"], 1),
    ):
        p = mi.preflight(KEY, mi.APPROVED_MODEL, client=f.client, env={})
        assert not p["ok"] and failed(p) == names and len(f.posts) == posts


def test_override_allows_only_the_exact_named_model():
    def run(model, served, accept):
        return mi.preflight(KEY, model, accept=accept, client=Fake(body(["ok"], served=served)).client, env={})["ok"]

    assert run("gemini-2.5-flash", mi.APPROVED_MODEL, mi.APPROVED_MODEL)
    assert run(mi.APPROVED_MODEL, "gemini-3.5-flash-lite-001", "gemini-3.5-flash-lite-001")
    assert not run(mi.APPROVED_MODEL, "gemini-3.5-flash-lite-002", "gemini-3.5-flash-lite-001")
    assert not run(mi.APPROVED_MODEL, None, "gemini-3.5-flash-lite-001")  # a missing name is never accepted
    assert not run(mi.APPROVED_MODEL, mi.APPROVED_MODEL, "gemini-3.5-flash-lite-001")  # naming another model excludes the approved one


# ---------- the benchmark runner ----------
@pytest.fixture()
def conn(test_db_url, monkeypatch):
    from app import db

    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    db.migrate(test_db_url)
    with db.connect(test_db_url) as c:
        repo.seed_fixtures(c)
        c.execute("DELETE FROM incidents WHERE source = 'collected'")
        c.commit()
        yield c
    db.close_pools()


def test_benchmark_runs_stops_and_never_scores_a_stopped_run(conn):
    f = Fake(body(["ok"]))
    res = evaluate.run_benchmark(conn, include_fixtures=True, client=f.client)
    assert res["scored"] == 2 and res["modelIdentity"]["status"] == "match" and res["modelIdentity"]["preflight"]["ok"] and res["modelIdentity"]["override"] is None
    assert "Served model reported by Google: gemini-3.5-flash-lite" in evaluate.to_markdown(res)
    for answers in ([body(["ok"], served="gemini-9-other")], [body(["ok"]), body(DOUBTFUL), body(["ok"], served="gemini-9-other")]):  # at preflight, mid-run
        f = Fake(*answers)
        with pytest.raises(mi.ModelIdentityError) as e:
            evaluate.run_benchmark(conn, include_fixtures=True, client=f.client)
        rep = evaluate.stopped_report(e.value)
        assert rep["status"] == "INCOMPLETE" and rep["preflight"] and rep["stoppedBy"]["servedModel"] == "gemini-9-other" and len(f.posts) == len(answers)
        assert not {"aegis", "rows", "summary", "scored"} & set(rep) and KEY not in json.dumps(rep)


def test_override_is_visible_in_the_report(conn):
    other = "gemini-3.5-flash-lite-001"
    res = evaluate.run_benchmark(conn, include_fixtures=True, accept_served_model=other, client=Fake(body(["ok"], served=other)).client)
    md = evaluate.to_markdown(res)
    assert "MODEL OVERRIDE" in md.splitlines()[0] and other in res["notes"][0]


def test_engine_never_receives_the_answer(conn):
    seen = []

    def spy(inc, *a):
        seen.append(inc)
        calls = [mi.from_rest(mi.APPROVED_MODEL, 200, 1, {"modelVersion": mi.APPROVED_MODEL})]
        return {"mode": "gemini", "hypotheses": [], "latencyMs": 1, "context": {"geminiCalls": calls}} if not a else {"services": [], "latencyMs": 1, "geminiCalls": calls}

    evaluate.run_eval(conn, include_fixtures=True, investigate_fn=spy, baseline_fn=spy)
    assert len(seen) == 4 and all(set(i) <= {"id", "window", "alerts", "telemetry", "dependencies"} and i["id"].startswith("case-") for i in seen)


def test_api_answers_409_and_saves_nothing(conn, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setenv("AEGIS_REQUIRE_AUTH", "0")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")  # refused by preflight before any request
    monkeypatch.setattr(main, "DATA_DIR", tmp_path)
    count = lambda: conn.execute("SELECT count(*) AS n FROM eval_runs").fetchone()["n"]  # noqa: E731
    before = count()
    with TestClient(main.app) as c:
        r = c.post("/api/evaluate?fixtures=1")
    assert r.status_code == 409 and r.json()["stopped"]["status"] == "INCOMPLETE" and KEY not in r.text and count() == before


# ---------- storage, history, cost, key ----------
def test_records_are_stored_in_the_existing_field_and_old_runs_stay_as_they_are(conn):
    from app import tenancy

    old = investigate(INC, gemini=lambda *a: gemini.GeminiReply(json.dumps(GOOD), 5, 5))  # a run from before: no records
    new = investigate(INC, gemini=Fake(body()))
    fid = repo.list_incidents(conn, None)[0]["id"]
    ids = [repo.save_investigation(conn, tenancy.ORIGINAL_ORG, fid, r) for r in (old, new)]
    ctx = [conn.execute("SELECT context FROM investigations WHERE id=%s", (i,)).fetchone()["context"] for i in ids]
    assert "geminiCalls" not in ctx[0] and ctx[1]["geminiCalls"][0]["responseId"] == "resp-1"
    assert KEY not in json.dumps([new, ctx[1]])
    assert repo.run_stats(conn, tenancy.ORIGINAL_ORG)["runs"] >= 2


def test_cost_counts_thinking_as_output_only_when_reported():
    from app.scoring import cost_per_incident, summarize

    run = {"rank": 1, "ms": 1, "tokensIn": 1000, "tokensOut": 100}
    assert cost_per_incident(summarize([{**run, "tokensThinking": 300}]), 1.0, 2.0) == pytest.approx((1000 + 400 * 2) / 1e6)
    assert summarize([run])["tokensThinkingPerIncident"] is None and cost_per_incident(summarize([run]), 1.0, 2.0) == pytest.approx((1000 + 100 * 2) / 1e6)
