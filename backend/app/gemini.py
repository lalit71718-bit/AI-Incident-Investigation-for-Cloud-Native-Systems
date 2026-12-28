"""One REST call to Gemini with bounded retries. Retries only 429 and 5xx, honours Retry-After, never loops forever."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import httpx

from .model_identity import from_rest

MAX_ATTEMPTS = 4
BASE_DELAY_S = 0.6
MAX_DELAY_S = 30.0


class GeminiError(Exception):
    def __init__(self, message: str, status: int = 0, retries: int = 0, waited_s: float = 0.0, calls: list[dict] | None = None):
        super().__init__(message)
        self.waited_s = waited_s
        self.status = status
        self.retries = retries
        self.calls = calls or []  # one identity record per HTTP request, failed ones included


@dataclass
class GeminiReply:
    text: str
    tokens_in: int | None = None
    tokens_out: int | None = None
    retries: int = 0
    waited_s: float = 0.0
    statuses: list[int] = field(default_factory=list)  # non-2xx statuses seen before the final result
    calls: list[dict] = field(default_factory=list)  # one identity record per HTTP request (see model_identity.py)


def _delay(attempt: int, retry_after: str | None) -> float:
    if retry_after:
        try:
            return min(max(float(retry_after), 0.0), MAX_DELAY_S)
        except ValueError:
            pass
    return min(BASE_DELAY_S * 2**attempt, MAX_DELAY_S)


def post(body: dict, key: str, model: str, *, client: httpx.Client | None = None, sleep=time.sleep, attempts: int = MAX_ATTEMPTS, timeout: float = 60) -> tuple[dict, GeminiReply]:
    """Sends one request, again after 429, 5xx or a network error. The answer as Google sent it, and what it cost."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    own = client is None
    client = client or httpx.Client(timeout=timeout)
    retries, waited, statuses, calls = 0, 0.0, [], []
    try:
        for attempt in range(attempts):
            t0 = time.monotonic()
            ms = lambda: round((time.monotonic() - t0) * 1000)  # noqa: E731
            try:
                res = client.post(url, headers={"x-goog-api-key": key}, json=body)
            except httpx.TransportError as e:  # network error: treat like a temporary failure
                statuses.append(0)
                calls.append(from_rest(model, 0, ms()))
                if attempt == attempts - 1:
                    raise GeminiError(f"Gemini request failed (network: {type(e).__name__})", 0, retries, waited, calls) from e
                d = _delay(attempt, None)
                sleep(d)
                waited += d
                retries += 1
                continue
            if res.status_code == 200:
                took = ms()
                try:
                    data = res.json()
                except ValueError as e:
                    e.calls = [*calls, from_rest(model, 200, took, None, res.headers)]
                    raise
                calls.append(from_rest(model, 200, took, data, res.headers))
                used = calls[-1]["tokens"]
                return data, GeminiReply("", used["input"], used["output"], retries, waited, statuses, calls)
            statuses.append(res.status_code)
            calls.append(from_rest(model, res.status_code, ms(), None, res.headers))
            if res.status_code == 429 or res.status_code >= 500:
                if attempt == attempts - 1:
                    raise GeminiError(f"Gemini request failed (HTTP {res.status_code}) after {retries} retries", res.status_code, retries, waited, calls)
                d = _delay(attempt, res.headers.get("retry-after"))
                sleep(d)
                waited += d
                retries += 1
                continue
            raise GeminiError(f"Gemini request failed (HTTP {res.status_code})", res.status_code, retries, waited, calls)
        raise GeminiError("Gemini request failed", 0, retries)
    finally:
        if own:
            client.close()


def call_gemini(prompt: str, key: str, model: str, *, client: httpx.Client | None = None, sleep=time.sleep) -> GeminiReply:
    data, reply = post({"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}}, key, model, client=client, sleep=sleep)
    try:
        reply.text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError):
        pass
    if not reply.text:
        raise GeminiError("empty model response", 200, reply.retries, calls=reply.calls)
    return reply
