from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Callable

from . import config
from .agent import adk_model_name, run_agent
from .context import select_context
from .core import assess_data, finalize, offline_hypotheses, redact_items
from .gemini import GeminiError, call_gemini

OnStep = Callable[[dict], None]


def _prompt(alerts: list[str], payload: str, note: str = "") -> str:
    return f"""You are an SRE assistant. Using ONLY the telemetry below, rank up to 3 likely root causes of the incident.
Alerts: {json.dumps(alerts)}
{note}Telemetry (JSON array): {payload}
Rules: cite evidence only by the "id" values above and include the service of each cited item. Do not invent ids. Say "low" confidence when evidence is thin.
Return JSON: an array of {{"title": string, "service": string, "confidence": "low"|"medium"|"high", "rationale": string, "evidence": [{{"id": string, "service": string}}]}}."""


def investigate(incident: dict, on_step: OnStep | None = None, *, gemini=call_gemini, agent_runner=run_agent, model_override=None, allow_gemini: bool = True) -> dict:
    started = time.monotonic()
    steps: list[dict] = []

    def push(name: str, detail: str):
        s = {"name": name, "detail": detail}
        steps.append(s)
        if on_step:
            on_step(s)

    clean = redact_items(incident["telemetry"])
    redactions = sum(1 for c, o in zip(clean, incident["telemetry"]) if c["text"] != o["text"])
    push("Alert intake", f"{len(incident['alerts'])} alerts grouped into one incident")
    push("Bounded telemetry fetch", f"{len(clean)} items in window {incident['window']}")
    push("Redaction", f"{redactions} item(s) redacted before analysis")

    dq = assess_data(clean)
    base_dq = {"dataQuality": dq}
    if dq["total"] == 0:
        # Nothing to analyse: do NOT call a model (it could only invent), say so plainly.
        push("Data quality", "no telemetry collected for this window; investigation not run")
        return {**base_dq, "mode": "no-data", "note": "No telemetry was collected for this incident window, so no diagnosis was attempted. Check the collector and the time window.", "redactions": 0, "tokensApprox": 0, "context": {"itemsIn": 0, "itemsSent": 0, "collapsed": 0, "dropped": 0}, "retries": 0, "hypotheses": [], "steps": steps, "latencyMs": round((time.monotonic() - started) * 1000)}
    partial = f"Partial telemetry: no {', '.join(dq['missing'])} items in this window; conclusions rest on what is present." if dq["missing"] else None
    if partial:
        push("Data quality", partial)

    key = config.gemini_key() if allow_gemini else None
    model = config.gemini_model()
    sent, ctx = select_context(clean)
    payload = json.dumps([{k: i[k] for k in ("id", "kind", "service", "ts", "text", "value") if k in i} for i in sent])
    tokens_approx = round(len(payload) / 4)
    base = {"redactions": redactions, "tokensApprox": tokens_approx, "context": ctx, **base_dq}
    if ctx["collapsed"] or ctx["dropped"]:
        push("Context control", f"sent {ctx['itemsSent']} of {ctx['itemsIn']} items ({ctx['collapsed']} repeated lines merged, {ctx['dropped']} low-signal items left out)")

    def done(extra: dict) -> dict:
        if partial:
            extra = {**extra, "note": ((extra.get("note") + " ") if extra.get("note") else "") + partial}
        return {**base, **extra, "steps": steps, "latencyMs": round((time.monotonic() - started) * 1000)}

    def audit_step(hyps):
        push("Evidence audit", f"{sum(1 for h in hyps if h['status'] == 'confirmed-by-verifier')}/{len(hyps)} hypotheses fully cited")

    if key:
        use_agent = os.environ.get("AEGIS_AGENT", "").lower() == "adk"
        retries = 0
        try:
            if use_agent:
                push("ADK agent", f"{model} with log, metric, trace and change tools")
                counter: dict = {}
                m = model_override or adk_model_name(model)
                os.environ.setdefault("GOOGLE_API_KEY", key)
                raw, tin, tout = asyncio.run(agent_runner(sent, incident["alerts"], m, counter))
                raw = raw[:3]
                push("Tool calls", f"{counter.get('calls', 0)} tool call(s), {counter.get('items_returned', 0)} items returned to the model")
                hyps = finalize(raw, clean)
                audit_step(hyps)
                return done({"mode": "gemini-adk", "model": model, "tokensIn": tin, "tokensOut": tout, "retries": 0, "toolCalls": counter.get("calls", 0), "hypotheses": hyps})
            push("Gemini request", f"sending ~{tokens_approx} tokens to {model}")
            reply = gemini(_prompt(incident["alerts"], payload, (partial + "\n") if partial else ""), key, model)
            retries = reply.retries
            parsed = json.loads(reply.text)
            raw = parsed[:3] if isinstance(parsed, list) else []
            push("Gemini hypothesis", f"{model} returned {len(raw)} hypotheses" + (f" after {retries} retries" if retries else ""))
            hyps = finalize(raw, clean)
            audit_step(hyps)
            return done({"mode": "gemini", "model": model, "tokensIn": reply.tokens_in, "tokensOut": reply.tokens_out, "retries": retries, "waitedMs": round(reply.waited_s * 1000), "hypotheses": hyps})
        except (GeminiError, ValueError, RuntimeError, Exception) as e:  # any model-side failure falls back, labelled honestly
            retries = getattr(e, "retries", retries)
            hyps = finalize(offline_hypotheses(clean), clean)
            push("Gemini hypothesis", "model call failed; fell back to offline rules")
            return done({"mode": "offline-heuristic", "note": f"Gemini unavailable: {e}. Showing the offline rule-based analysis instead.", "retries": retries, "failed": True, "waitedMs": round(getattr(e, "waited_s", 0) * 1000), "hypotheses": hyps})

    hyps = finalize(offline_hypotheses(clean), clean)
    push("Offline analysis", "rule-based scoring (no model call: daily Gemini limit reached)" if not allow_gemini else "rule-based scoring (no model; set GEMINI_API_KEY to use Gemini)")
    audit_step(hyps)
    return done({"mode": "offline-heuristic", "note": ("This public demo reached its daily Gemini limit: this is a transparent rule-based analysis, not a model result. Try again tomorrow." if not allow_gemini else "No GEMINI_API_KEY set: this is a transparent rule-based analysis, not a model result."), "retries": 0, "hypotheses": hyps})
