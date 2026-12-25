import json
import os

import httpx
import pytest

from app import agent, gemini
from app.gemini import GeminiError, call_gemini
from app.investigate import investigate

INC = {
    "id": "t", "title": "t", "window": "w", "alerts": ["a"],
    "telemetry": [
        {"id": "l1", "kind": "log", "service": "pay", "ts": "10:00:00", "text": "ERROR timeout Bearer abc123456789"},
        {"id": "s1", "kind": "span", "service": "pay", "ts": "10:00:00", "text": "Charge", "value": 2800},
        {"id": "m1", "kind": "metric", "service": "cart", "ts": "10:00:00", "text": "cpu_percent", "value": 20},
        {"id": "e1", "kind": "event", "service": "pay", "ts": "09:00:00", "text": "config changed"},
    ],
}


def test_tools_are_bounded_and_filtered():
    items = [{"id": f"l{i}", "kind": "log", "service": "pay", "ts": "0", "text": f"ERROR {i}"} for i in range(100)]
    counter = {}
    q_logs, q_metrics, q_traces, changes = agent.build_tools(items, counter)
    r = q_logs(service="pay")
    assert len(r["items"]) == agent.MAX_TOOL_ITEMS and r["truncated"] and r["total_matches"] == 100
    assert q_logs(contains="ERROR 77")["total_matches"] == 1
    assert q_metrics()["items"] == []
    assert counter["calls"] == 3


def test_gemini_retry_after_and_counters():
    sleeps, calls = [], []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "2"})
        if len(calls) == 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "[]"}]}}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 2}})

    c = httpx.Client(transport=httpx.MockTransport(handler))
    r = call_gemini("p", "k", "m", client=c, sleep=sleeps.append)
    assert r.text == "[]" and r.retries == 2 and r.tokens_in == 10 and r.statuses == [429, 503]
    assert sleeps[0] == 2.0 and sleeps[1] == 1.2  # Retry-After honoured, then exponential backoff


def test_gemini_gives_up_after_bounded_attempts():
    calls = []
    c = httpx.Client(transport=httpx.MockTransport(lambda req: (calls.append(1), httpx.Response(429))[1]))
    with pytest.raises(GeminiError) as e:
        call_gemini("p", "k", "m", client=c, sleep=lambda s: None)
    assert len(calls) == gemini.MAX_ATTEMPTS and e.value.status == 429 and e.value.retries == gemini.MAX_ATTEMPTS - 1


def test_gemini_does_not_retry_client_errors():
    calls = []
    c = httpx.Client(transport=httpx.MockTransport(lambda req: (calls.append(1), httpx.Response(400))[1]))
    with pytest.raises(GeminiError):
        call_gemini("p", "k", "m", client=c, sleep=lambda s: None)
    assert len(calls) == 1


def test_investigate_offline_without_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    r = investigate(INC)
    assert r["mode"] == "offline-heuristic" and r["redactions"] == 1 and "No GEMINI_API_KEY" in r["note"]


def test_investigate_falls_back_when_gemini_fails(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)

    def boom(*a, **k):
        raise GeminiError("Gemini request failed (HTTP 429) after 3 retries", 429, 3)

    r = investigate(INC, gemini=boom)
    assert r["mode"] == "offline-heuristic" and r["failed"] and r["retries"] == 3 and "429" in r["note"]


def test_investigate_flags_fabricated_citation(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("AEGIS_AGENT", raising=False)
    out = [{"title": "x", "service": "pay", "confidence": "high", "rationale": "r", "evidence": [{"id": "l1", "service": "pay"}, {"id": "l99", "service": "pay"}]}]
    seen = {}

    def fake(prompt, key, model):
        seen["prompt"] = prompt
        return gemini.GeminiReply(json.dumps(out), 100, 20, retries=1)

    r = investigate(INC, gemini=fake)
    h = r["hypotheses"][0]
    assert r["mode"] == "gemini" and r["retries"] == 1 and r["tokensIn"] == 100
    assert h["status"] == "hypothesis" and h["confidence"] == "low"
    assert [e["verified"] for e in h["evidence"]] == [True, False]
    assert "abc123456789" not in seen["prompt"]  # secret redacted before reaching the model


def test_adk_agent_runs_tool_loop_with_fake_model(monkeypatch):
    """Real ADK Runner + tools, scripted model (no network): proves the tool loop and bounded tool use work."""
    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types

    class Fake(BaseLlm):
        model: str = "fake"
        turn: int = 0

        async def generate_content_async(self, llm_request, stream=False):
            answered = sum(1 for c in llm_request.contents for p in (c.parts or []) if p.function_response)
            procedure = [("list_service_calls", {}), ("list_changes", {}), ("query_logs", {"service": "pay"})]
            if answered < len(procedure):
                name, args = procedure[answered]
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(function_call=types.FunctionCall(name=name, args=args))]))
            else:
                ans = [{"title": "pay slow", "service": "pay", "confidence": "high", "rationale": "r", "evidence": [{"id": "l1", "service": "pay"}]}]
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="```json\n" + json.dumps(ans) + "\n```")]))

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("AEGIS_AGENT", "adk")
    r = investigate(INC, model_override=Fake())
    assert r["mode"] == "gemini-adk" and r["toolCalls"] == 3
    assert r["hypotheses"][0]["status"] == "confirmed-by-verifier"
