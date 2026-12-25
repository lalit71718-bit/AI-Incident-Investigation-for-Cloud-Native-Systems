"""The named baseline: ONE prompt with the raw redacted telemetry as plain text. No ids, no tools, no citation verifier, no context control.
Its specific limitation (see docs/EVALUATION.md): it returns service names only, so nothing it says can be checked against the telemetry."""
from __future__ import annotations

import json

from .core import redact_items
from .gemini import call_gemini
from .model_identity import OnCall, sum_tokens


def baseline_raw(incident: dict, key: str, model: str, gemini=call_gemini, on_call: OnCall | None = None) -> dict:
    import time

    t0 = time.monotonic()
    lines = "\n".join(
        f"{t['ts']} [{t['kind']}] {t['service']}: {t['text']}" + (f" = {t['value']}" if t.get("value") is not None else "")
        for t in redact_items(incident["telemetry"])
    )
    prompt = f"""Here are the alerts and raw telemetry for an incident in a microservice system.
Alerts: {'; '.join(incident['alerts'])}
Telemetry:
{lines}

Which service is the root cause? Return JSON: an array of up to 3 service names, most likely first."""

    def note_calls(records: list[dict]) -> list[dict]:
        for r in records:
            r["purpose"] = "raw-baseline"
            if on_call:
                on_call(r)
        return records

    try:
        reply = gemini(prompt, key, model)
    except Exception as e:
        note_calls(getattr(e, "calls", []))
        raise
    calls = note_calls(reply.calls)
    parsed = json.loads(reply.text)
    services = [x for x in (parsed if isinstance(parsed, list) else []) if isinstance(x, str)][:3]
    return {"services": services, "tokensIn": reply.tokens_in, "tokensOut": reply.tokens_out, "retries": reply.retries, "latencyMs": round((time.monotonic() - t0) * 1000), "geminiCalls": calls, "tokenUsage": sum_tokens(calls)}
