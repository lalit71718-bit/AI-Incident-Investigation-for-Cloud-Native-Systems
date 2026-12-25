"""Google ADK agent with read-only telemetry tools. The agent can only look at the bounded, redacted window of ONE incident;
its answer is still checked by the plain-code citation verifier, so a bad citation is flagged exactly as in the single-prompt path."""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from functools import cached_property
from typing import Any, Callable

from .model_identity import OnCall, from_rest, from_sdk

MAX_TOOL_ITEMS = 25  # hard cap on what one tool call can return: keeps context bounded

INSTRUCTION = """You are an SRE assistant investigating ONE incident. You have read-only tools over a bounded window of logs, metrics, traces and change events.
Follow this procedure: 1) list_service_calls, 2) list_changes, 3) query_metrics, 4) query_traces, 5) query_logs. query_logs is refused until steps 1 and 2 are done.
Then rank up to 3 likely root causes. Rank causes, not symptoms: a service that fails only because a service it calls is failing is a victim. Cite evidence ONLY by the "id" values the tools returned, with the service of each cited item. Never invent ids.
Use low confidence when evidence is thin. If nothing you find shows a fault, or it is too little to name a cause, reply with an empty array [] instead of guessing. When done, reply with ONLY a JSON array of
{"title": string, "service": string, "confidence": "low"|"medium"|"high", "rationale": string, "evidence": [{"id": string, "service": string}]}."""


REQUIRED_FIRST = ("list_service_calls", "list_changes")


def build_sop_tools(items: list[dict], counter: dict, service_map: dict) -> list[Callable]:
    """The telemetry tools plus the service calls, with the order of the procedure enforced: logs are the noisiest source, so they come last."""
    logs, metrics, traces, changes = build_tools(items, counter)
    done: list[str] = counter.setdefault("procedure", [])

    def list_service_calls() -> dict:
        """List which service called which, with failed calls, and the services where the trouble seems to stop. Call this first."""
        counter["calls"] = counter.get("calls", 0) + 1
        done.append("list_service_calls")
        return {"source": service_map["source"], "calls": service_map["edges"][:40], "deepest_trouble": service_map["deepest"]}

    def list_changes(service: str = "") -> dict:
        """List recent deployment/config change events. Args: service: exact name or empty for all."""
        done.append("list_changes")
        return changes(service)

    def query_logs(service: str = "", contains: str = "") -> dict:
        """Search log lines. Refused until list_service_calls and list_changes were called. Args: service: exact service name or empty for all; contains: case-insensitive substring or empty."""
        missing = [s for s in REQUIRED_FIRST if s not in done]
        if missing:
            counter["refused"] = counter.get("refused", 0) + 1
            return {"error": f"Procedure: call {' and '.join(missing)} first."}
        return logs(service, contains)

    return [list_service_calls, list_changes, metrics, traces, query_logs]


def build_tools(items: list[dict], counter: dict | None = None) -> list[Callable]:
    counter = counter if counter is not None else {}

    def _pack(rows: list[dict]) -> dict:
        counter["calls"] = counter.get("calls", 0) + 1
        counter["items_returned"] = counter.get("items_returned", 0) + min(len(rows), MAX_TOOL_ITEMS)
        out = [{k: r[k] for k in ("id", "service", "ts", "text", "value") if k in r} for r in rows[:MAX_TOOL_ITEMS]]
        return {"items": out, "total_matches": len(rows), "truncated": len(rows) > MAX_TOOL_ITEMS}

    def query_logs(service: str = "", contains: str = "") -> dict:
        """Search log lines. Args: service: exact service name or empty for all; contains: case-insensitive substring or empty."""
        rows = [i for i in items if i["kind"] == "log" and (not service or i["service"] == service) and (not contains or contains.lower() in i["text"].lower())]
        return _pack(rows)

    def query_metrics(service: str = "") -> dict:
        """List metric samples (name in text, number in value). Args: service: exact service name or empty for all."""
        return _pack([i for i in items if i["kind"] == "metric" and (not service or i["service"] == service)])

    def query_traces(service: str = "", min_ms: float = 0.0) -> dict:
        """List trace spans (value is duration in ms). Args: service: exact name or empty; min_ms: only spans at least this slow."""
        return _pack([i for i in items if i["kind"] == "span" and (not service or i["service"] == service) and (i.get("value") or 0) >= min_ms])

    def list_changes(service: str = "") -> dict:
        """List recent deployment/config change events. Args: service: exact name or empty for all."""
        return _pack([i for i in items if i["kind"] == "event" and (not service or i["service"] == service)])

    return [query_logs, query_metrics, query_traces, list_changes]


def build_agent(items: list[dict], model: Any, counter: dict, service_map: dict):
    from google.adk.agents import Agent

    return Agent(name="aegis_investigator", model=model, instruction=INSTRUCTION, tools=build_sop_tools(items, counter, service_map))


def recording_model(name: str, on_record: OnCall) -> Any:
    """The model ADK would create for `name`, with an identity record of every request. ADK 1.3.0 passes on only the answer and the token counts,
    so the record is taken one level lower, from the Google client. The request itself is not changed."""
    from google.adk.models.google_llm import Gemini

    class RecordingGemini(Gemini):
        @cached_property
        def api_client(self):
            client = super().api_client
            models = client.aio.models
            original = models.generate_content

            async def generate_content(*, model, contents, config=None):
                t0 = time.monotonic()
                ms = lambda: round((time.monotonic() - t0) * 1000)  # noqa: E731
                try:
                    response = await original(model=model, contents=contents, config=config)
                except Exception as e:
                    code = getattr(e, "code", None)
                    on_record(from_rest(model, code if isinstance(code, int) else 0, ms()))
                    raise
                on_record(from_sdk(model, ms(), response))
                return response

            models.generate_content = generate_content
            return client

    return RecordingGemini(model=name)


def parse_agent_json(text: str) -> list[dict]:
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    data = json.loads(t)
    return data if isinstance(data, list) else []


async def run_agent(items: list[dict], alerts: list[str], model: Any, counter: dict, *, service_map: dict, findings: str = "") -> tuple[list[dict], int | None, int | None]:
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    agent = build_agent(items, model, counter, service_map)
    svc = InMemorySessionService()
    sid = str(uuid.uuid4())
    await svc.create_session(app_name="aegis", user_id="u", session_id=sid)
    runner = Runner(agent=agent, app_name="aegis", session_service=svc)
    msg = types.Content(role="user", parts=[types.Part(text=f"Alerts: {json.dumps(alerts)}\nFindings of the standard checks:\n{findings}\nInvestigate with your tools.")])
    final, tin, tout = "", 0, 0
    async for ev in runner.run_async(user_id="u", session_id=sid, new_message=msg):
        um = getattr(ev, "usage_metadata", None)
        if um:
            tin += um.prompt_token_count or 0
            tout += um.candidates_token_count or 0
        if ev.is_final_response() and ev.content and ev.content.parts:
            final = "".join(p.text or "" for p in ev.content.parts)
    if not final:
        raise RuntimeError("agent returned no final answer")
    return parse_agent_json(final), tin or None, tout or None


def adk_model_name(name: str) -> str:
    os.environ.setdefault("GOOGLE_GENAI_USE_VERTEXAI", "FALSE")
    return name
