"""Which model really answered, and what it used.

Google can answer a request with another model than the one asked for, so AEGIS keeps the identity Google reports with every response.
A value Google does not send is None and is named in "unavailable": it is never filled in from the requested name, guessed or set to zero.
Benchmarks go further: `preflight` runs before the first incident and `IdentityGuard` stops the run when another model answers."""
from __future__ import annotations

import json
import os
from typing import Any, Callable

import httpx

APPROVED_MODEL = "gemini-3.5-flash-lite"  # the only model a benchmark may use without an explicit override
API = "https://generativelanguage.googleapis.com/v1beta"
TIER_HEADER = "x-gemini-service-tier"
TOKENS = ("input", "output", "thinking", "total")
OnCall = Callable[[dict], None]


class ModelIdentityError(Exception):
    """Stops a benchmark. Deliberately not a GeminiError or ValueError: the fallback to offline rules must never hide it."""

    def __init__(self, message: str, record: dict | None = None, preflight: dict | None = None):
        super().__init__(message)
        self.record = record
        self.preflight = preflight


def _text(v: Any) -> str | None:
    v = getattr(v, "value", v)  # the SDK uses enums
    return v if isinstance(v, str) and v else None


def _count(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def model_name(v: Any) -> str | None:
    s = _text(v)
    return s.removeprefix("models/") or None if s else None


def _record(requested: str, status: int, latency_ms: int, *, version=None, response_id=None, tier=None, tier_header=None, stage=None, tokens: dict | None = None) -> dict:
    version, tier, tier_header, t = _text(version), _text(tier), _text(tier_header), tokens or {}
    served = model_name(version)
    r = {
        "requestedModel": requested,
        "servedModel": served,  # Google reports one value: this is modelVersion without a leading "models/"
        "modelVersion": version,
        "responseId": _text(response_id),
        "serviceTier": tier or tier_header,
        "serviceTierSource": "response body" if tier else "response header" if tier_header else None,
        "modelStage": _text(stage),
        "latencyMs": latency_ms,  # this request only, without waiting before a retry
        "httpStatus": status,  # 0: no HTTP answer
        "tokens": {k: _count(t.get(k)) for k in (*TOKENS, "cached", "toolPrompt")},
        "identity": "unavailable" if served is None else "match" if served == model_name(requested) else "mismatch",
    }
    r["unavailable"] = [k for k in ("servedModel", "modelVersion", "responseId", "serviceTier") if r[k] is None] + [f"tokens.{k}" for k in TOKENS if r["tokens"][k] is None]
    return r


def from_rest(requested: str, status: int, latency_ms: int, data: Any = None, headers: Any = None) -> dict:
    d = data if isinstance(data, dict) else {}
    u = d.get("usageMetadata") if isinstance(d.get("usageMetadata"), dict) else {}
    s = d.get("modelStatus") if isinstance(d.get("modelStatus"), dict) else {}
    return _record(requested, status, latency_ms, version=d.get("modelVersion"), response_id=d.get("responseId"), tier=u.get("serviceTier"),
                   tier_header=(headers or {}).get(TIER_HEADER), stage=s.get("modelStage"),
                   tokens={"input": u.get("promptTokenCount"), "output": u.get("candidatesTokenCount"), "thinking": u.get("thoughtsTokenCount"),
                           "total": u.get("totalTokenCount"), "cached": u.get("cachedContentTokenCount"), "toolPrompt": u.get("toolUsePromptTokenCount")})


def from_sdk(requested: str, latency_ms: int, response: Any) -> dict:
    """google-genai 1.75.0 drops usageMetadata.serviceTier, so on this path the tier can only come from the response header."""
    u, http = getattr(response, "usage_metadata", None), getattr(response, "sdk_http_response", None)
    headers = {k.lower(): v for k, v in (getattr(http, "headers", None) or {}).items()}
    return _record(requested, 200, latency_ms, version=getattr(response, "model_version", None), response_id=getattr(response, "response_id", None),
                   tier=getattr(u, "service_tier", None), tier_header=headers.get(TIER_HEADER), stage=getattr(getattr(response, "model_status", None), "model_stage", None),
                   tokens={"input": getattr(u, "prompt_token_count", None), "output": getattr(u, "candidates_token_count", None), "thinking": getattr(u, "thoughts_token_count", None),
                           "total": getattr(u, "total_token_count", None), "cached": getattr(u, "cached_content_token_count", None), "toolPrompt": getattr(u, "tool_use_prompt_token_count", None)})


def sum_tokens(records: list[dict]) -> dict:
    """Totals over the answered requests. A total is None when any of them did not report it: a partial sum would look complete."""
    answered = [r for r in records if r["httpStatus"] == 200]
    return {k: sum(r["tokens"][k] for r in answered) if answered and all(r["tokens"][k] is not None for r in answered) else None for k in TOKENS}


def summarize_identity(records: list[dict]) -> dict:
    answered = [r for r in records if r["httpStatus"] == 200]
    seen = {r["identity"] for r in answered}
    status = "mismatch" if "mismatch" in seen else "match" if seen == {"match"} else "unavailable"
    return {"status": status, "requested": sorted({r["requestedModel"] for r in records}), "served": sorted({r["servedModel"] for r in answered if r["servedModel"]})}


def require_verified(records: list[dict] | None, expected: str | None = None) -> None:
    """Fail closed: an answer counts in a benchmark only with a record of the model that gave it."""
    answered = [r for r in records or [] if r.get("httpStatus") == 200]
    if not answered:
        raise ModelIdentityError("Benchmark stopped: an answer arrived without a model identity record, so it is not known which model gave it.")
    if expected:
        guard = IdentityGuard(expected)
        for r in answered:
            guard(r)


def answer_failure(result: dict, expected: str) -> str | None:
    """Why an investigation of a model benchmark must not count, or None when a verified model answered. Raises ModelIdentityError when a model
    answered but its identity is missing or wrong. An answer of the offline rules after a failed request is not the model's answer."""
    if not result["mode"].startswith("gemini"):
        return result.get("note") or f"no model answer ({result['mode']})"
    require_verified((result.get("context") or {}).get("geminiCalls"), expected)
    return None


class IdentityGuard:
    """Checks every answered request of a benchmark. A failed request (for example HTTP 429) names no model and stays an ordinary model failure."""

    def __init__(self, expected: str):
        self.expected = expected
        self.records: list[dict] = []

    def __call__(self, record: dict) -> None:
        self.records.append(record)
        if record["httpStatus"] != 200 or record["servedModel"] == self.expected:
            return
        got = f"was {record['servedModel']}" if record["servedModel"] else "is unavailable (Google did not report it)"
        raise ModelIdentityError(f"Benchmark stopped: the served model {got}, expected {self.expected}.", record)


def _vertex_settings(env) -> list[str]:
    on = [k for k in ("GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE") if (env.get(k) or "").strip().lower() in ("1", "true")]
    return on + [k for k in ("GOOGLE_GEMINI_BASE_URL",) if env.get(k)]


def preflight(key: str | None, model: str, *, accept: str | None = None, client: httpx.Client | None = None, env=None) -> dict:
    """Run before a benchmark. The first failed check ends it, so a wrong setting costs no model call. At most one tiny generation request.
    `accept` is the exact served model to allow instead of APPROVED_MODEL. The report never contains the key."""
    from .gemini import GeminiError, call_gemini

    env = os.environ if env is None else env
    expected = accept or APPROVED_MODEL
    out: dict = {"ok": False, "requestedModel": model, "expectedServedModel": expected, "override": accept, "checks": [], "record": None}

    def check(name: str, ok: bool, detail: str) -> bool:
        out["checks"].append({"name": name, "ok": ok, "detail": detail})
        return ok

    if not check("API key", bool(key), "present" if key else "GEMINI_API_KEY is not set"):
        return out
    if not check("Requested model", model == APPROVED_MODEL or accept is not None, f"{model}" if model == APPROVED_MODEL else f"{model} is not the approved model {APPROVED_MODEL}" + ("; allowed by the override" if accept else "")):
        return out
    bad = _vertex_settings(env)
    if not check("Gemini Developer API", not bad, f"another API is configured by {', '.join(bad)}" if bad else "Vertex AI is off"):
        return out
    if env.get("GOOGLE_API_KEY") and env.get("GOOGLE_API_KEY") != key and not check("One key", False, "GOOGLE_API_KEY differs from GEMINI_API_KEY, so the agent path would use another key"):
        return out
    own = client is None
    client = client or httpx.Client(timeout=60)
    try:
        try:
            res = client.get(f"{API}/models/{model}", headers={"x-goog-api-key": key})
            methods = res.json().get("supportedGenerationMethods") if res.status_code == 200 else None
            ok = "generateContent" in (methods or [])
            detail = "model found and supports generateContent" if ok else f"HTTP {res.status_code}" if res.status_code != 200 else "model does not list generateContent"
        except (httpx.HTTPError, ValueError, AttributeError) as e:
            ok, detail = False, f"request failed ({type(e).__name__})"
        if not check("API access", ok, detail):
            return out
        try:
            reply = call_gemini('Return this JSON array and nothing else: ["ok"]', key, model, client=client)
        except (GeminiError, ValueError) as e:
            calls = getattr(e, "calls", [])
            out["record"] = calls[-1] if calls else None
            check("Test request", False, str(e) if isinstance(e, GeminiError) else "the response was not valid JSON")
            return out
        out["record"] = rec = {**reply.calls[-1], "purpose": "preflight"}
        check("Test request", True, "answered")
        served = check("Served model", rec["servedModel"] == expected, f"{rec['servedModel'] or 'unavailable'}, expected {expected}")
        try:
            is_json = isinstance(json.loads(reply.text), list)
        except ValueError:
            is_json = False
        out["ok"] = check("JSON answer", is_json, "a JSON array, as requested" if is_json else "not the requested JSON array") and served
        return out
    finally:
        if own:
            client.close()


def require_preflight(key: str | None, model: str, *, accept: str | None = None, **kw) -> dict:
    p = preflight(key, model, accept=accept, **kw)
    if not p["ok"]:
        failed = "; ".join(f"{c['name']}: {c['detail']}" for c in p["checks"] if not c["ok"])
        raise ModelIdentityError(f"Preflight failed, no incident was sent. {failed}", p["record"], p)
    return p
