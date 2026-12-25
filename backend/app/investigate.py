from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Callable

from . import config, sop
from .agent import adk_model_name, recording_model, run_agent
from .context import select_context
from .core import assess_data, finalize, merge_same_service, offline_hypotheses, redact, redact_items
from .depmap import build_map, norm
from .figures import wrong_figures
from .gemini import GeminiError, call_gemini
from .isolation import engine_input
from .model_identity import ModelIdentityError, OnCall, require_verified, sum_tokens, summarize_identity

OnStep = Callable[[dict], None]


NO_GUESS = "If nothing in the telemetry shows a fault, or it is too little to name a cause, return an empty array [] instead of guessing."


def _prompt(alerts: list[str], payload: str, note: str = "", findings: str = "", retry: str = "") -> str:
    return f"""You are an SRE assistant. Using ONLY the telemetry below, rank up to 3 likely root causes of the incident.
Alerts: {json.dumps(alerts)}
{note}Findings of the standard checks (made by code, with the ids they rest on):
{findings}
Telemetry (JSON array): {payload}
Rules: cite evidence only by the "id" values above and include the service of each cited item. Do not invent ids. Say "low" confidence when evidence is thin.
Rank causes, not symptoms: a service that fails only because a service it calls is failing is a victim, so do not name it as a cause unless there is evidence of a fault of its own. The findings are a guide; if the telemetry contradicts them, follow the telemetry and say so.
{NO_GUESS}
{retry}Return JSON: an array of {{"title": string, "service": string, "confidence": "low"|"medium"|"high", "rationale": string, "evidence": [{{"id": string, "service": string}}]}}."""


def investigate(incident: dict, on_step: OnStep | None = None, *, gemini=call_gemini, agent_runner=run_agent, model_override=None, allow_gemini: bool = True, on_call: OnCall | None = None) -> dict:
    """`on_call` sees the identity record of every Gemini request as it happens; a benchmark uses it to stop (ModelIdentityError)."""
    started = time.monotonic()
    incident = engine_input(incident)  # observations only, whatever the caller passes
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
    service_map = build_map(clean, incident.get("dependencies"))
    base_dq = {"dataQuality": dq, "serviceMap": service_map}
    if dq["total"] == 0:
        # Nothing to analyse: do NOT call a model (it could only invent), say so plainly.
        push("Data quality", "no telemetry collected for this window; investigation not run")
        return {**base_dq, "mode": "no-data", "note": "No telemetry was collected for this incident window, so no diagnosis was attempted. Check the collector and the time window.", "redactions": 0, "tokensApprox": 0, "context": {"itemsIn": 0, "itemsSent": 0, "collapsed": 0, "dropped": 0}, "retries": 0, "hypotheses": [], "outcome": "insufficient", "outcomeReason": "No telemetry was collected.", "sop": [], "steps": steps, "latencyMs": round((time.monotonic() - started) * 1000)}
    partial = f"Partial telemetry: no {', '.join(dq['missing'])} items in this window; conclusions rest on what is present." if dq["missing"] else None
    if partial:
        push("Data quality", partial)

    checks = sop.run_checks([redact(a) for a in incident["alerts"]], clean, service_map)
    findings = sop.findings_text(checks)
    push("Standard checks", f"{sum(1 for c in checks if c['status'] == 'found')} of {len(checks)} checks found something")

    key = config.gemini_key() if allow_gemini else None
    model = config.gemini_model()
    sent, ctx = select_context(clean)
    payload = json.dumps([{k: i[k] for k in ("id", "kind", "service", "ts", "text", "value") if k in i} for i in sent])
    tokens_approx = round((len(payload) + len(findings)) / 4)
    base = {"redactions": redactions, "tokensApprox": tokens_approx, "context": ctx, **base_dq}
    if ctx["collapsed"] or ctx["dropped"]:
        push("Context control", f"sent {ctx['itemsSent']} of {ctx['itemsIn']} items ({ctx['collapsed']} repeated lines merged, {ctx['dropped']} low-signal items left out)")

    calls: list[dict] = []

    def note_calls(purpose: str, records: list[dict]) -> None:
        for r in records:
            r["purpose"] = purpose
            calls.append(r)
            if on_call:
                on_call(r)

    def ask(purpose: str, prompt: str):
        try:
            reply = gemini(prompt, key, model)
        except Exception as e:
            note_calls(purpose, getattr(e, "calls", []))
            raise
        note_calls(purpose, reply.calls)
        if on_call:
            require_verified(reply.calls)
        return reply

    def done(extra: dict) -> dict:
        if calls:  # saved in the existing "context" field, so no database change is needed
            extra = {**extra, "context": {**base["context"], "geminiCalls": calls}, "tokenUsage": sum_tokens(calls), "modelIdentity": summarize_identity(calls)}
        if partial:
            extra = {**extra, "note": ((extra.get("note") + " ") if extra.get("note") else "") + partial}
        return {**base, **extra, "steps": steps, "latencyMs": round((time.monotonic() - started) * 1000)}

    def conclude(hyps) -> dict:
        """Check 7, for answers from any source."""
        sop.apply_judgement(hyps, clean, service_map)
        step = sop.judgement_step(hyps)
        push("Cause or victim", step["finding"])
        out = sop.outcome(hyps, clean, service_map)
        if out["outcome"] != "diagnosis":
            for h in hyps:  # a model can still name something: it stays visible, but not with confidence
                h["confidence"] = "low"
        push("Outcome", out["outcomeReason"])
        base["context"] = {**base["context"], "outcome": out["outcome"]}  # saved with the run, no database change needed
        return {"hypotheses": hyps, "sop": [*checks, step], **out}

    def audit_step(hyps):
        push("Evidence audit", f"{sum(1 for h in hyps if h['status'] == 'confirmed-by-verifier')}/{len(hyps)} hypotheses fully cited")

    def check_figures(hyps):
        """Only for answers of a model. The rules of AEGIS write no numbers of their own."""
        for h in hyps:
            h["figures"] = wrong_figures(h, clean)
        if n := sum(len(h["figures"]) for h in hyps):
            push("Number check", f"{n} number(s) in the answers are not in the cited evidence")

    if key:
        use_agent = os.environ.get("AEGIS_AGENT", "").lower() == "adk"
        retries = 0
        try:
            if use_agent:
                push("ADK agent", f"{model} with log, metric, trace and change tools")
                counter: dict = {}
                m = model_override or recording_model(adk_model_name(model), lambda r: note_calls("agent-step", [r]))
                os.environ.setdefault("GOOGLE_API_KEY", key)
                raw, tin, tout = asyncio.run(agent_runner(sent, incident["alerts"], m, counter, service_map=service_map, findings=findings))
                if on_call:
                    require_verified(calls)
                raw = raw[:3]
                push("Tool calls", f"{counter.get('calls', 0)} tool call(s), {counter.get('items_returned', 0)} items returned to the model")
                hyps = merge_same_service(finalize(raw, clean))
                audit_step(hyps)
                check_figures(hyps)
                return done({"mode": "gemini-adk", "model": model, "tokensIn": tin, "tokensOut": tout, "retries": 0, "toolCalls": counter.get("calls", 0), **conclude(hyps)})
            push("Gemini request", f"sending ~{tokens_approx} tokens to {model}")
            note = (partial + "\n") if partial else ""
            reply = ask("first-answer", _prompt(incident["alerts"], payload, note, findings))
            retries = reply.retries
            parsed = json.loads(reply.text)
            raw = parsed[:3] if isinstance(parsed, list) else []
            push("Gemini hypothesis", f"{model} returned {len(raw)} hypotheses" + (f" after {retries} retries" if retries else ""))
            hyps = merge_same_service(finalize(raw, clean))
            sop.apply_judgement(hyps, clean, service_map)
            used, outcome = [reply], None
            if sop.needs_second_look(hyps):
                # One extra call at most. The first answer stands if the second one fails or cites nothing real.
                doubt = hyps[0]["check"]["reason"]
                push("Second look", f"asked {model} to reconsider: {doubt}")
                base["context"] = ctx = {**ctx, "modelCalls": 2}
                outcome = "The model was asked to reconsider, but gave no usable new answer."
                try:
                    again = ask("second-look", _prompt(incident["alerts"], payload, note, findings, f"Your previous first answer was {json.dumps(hyps[0]['service'])}: {json.dumps(hyps[0]['title'])}. A check objects: {doubt} Think again. Keep the answer if the telemetry supports it, and say why in the rationale.\n"))
                    used.append(again)
                    parsed = json.loads(again.text)
                    second = merge_same_service(finalize([h for h in parsed if isinstance(h, dict)][:3] if isinstance(parsed, list) else [], clean))
                    if parsed == [] and not any(n["status"] == "trouble" for n in service_map["nodes"]):
                        outcome, hyps = "The model reconsidered and withdrew its answer.", []
                    elif second and second[0]["status"] != "unsupported":
                        changed = norm(second[0]["service"]) != norm(hyps[0]["service"])
                        outcome = f"The model reconsidered and {'changed its first answer from ' + hyps[0]['service'] + ' to ' + second[0]['service'] if changed else 'kept its first answer'}."
                        hyps = second
                except (GeminiError, ValueError, TypeError, AttributeError) as e:  # a malformed second answer must not cost us the first
                    retries += getattr(e, "retries", 0)
            audit_step(hyps)
            check_figures(hyps)
            total = lambda field: sum(getattr(r, field) or 0 for r in used) or None  # noqa: E731
            return done({"mode": "gemini", "model": model, "tokensIn": total("tokens_in"), "tokensOut": total("tokens_out"), "retries": retries + sum(r.retries for r in used[1:]), "waitedMs": round(sum(r.waited_s for r in used) * 1000), "reconsidered": outcome, **conclude(hyps)})
        except ModelIdentityError:
            raise  # a benchmark must stop here, not continue with offline rules
        except (GeminiError, ValueError, RuntimeError, Exception) as e:  # any model-side failure falls back, labelled honestly
            retries = getattr(e, "retries", retries)
            hyps = finalize(offline_hypotheses(clean, service_map), clean)
            push("Gemini hypothesis", "model call failed; fell back to offline rules")
            return done({"mode": "offline-heuristic", "note": f"Gemini unavailable: {e}. Showing the offline rule-based analysis instead.", "retries": retries, "failed": True, "waitedMs": round(getattr(e, "waited_s", 0) * 1000), **conclude(hyps)})

    hyps = finalize(offline_hypotheses(clean, service_map), clean)
    push("Offline analysis", "rule-based scoring (no model call: daily Gemini limit reached)" if not allow_gemini else "rule-based scoring (no model; set GEMINI_API_KEY to use Gemini)")
    audit_step(hyps)
    return done({"mode": "offline-heuristic", "note": ("This public demo reached its daily Gemini limit: this is a transparent rule-based analysis, not a model result. Try again tomorrow." if not allow_gemini else "No GEMINI_API_KEY set: this is a transparent rule-based analysis, not a model result."), "retries": 0, **conclude(hyps)})
