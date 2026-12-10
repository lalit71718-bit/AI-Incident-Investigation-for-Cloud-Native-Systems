"""One REST call to Gemini with bounded retries. Retries only 429 and 5xx, honours Retry-After, never loops forever."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import httpx

MAX_ATTEMPTS = 4
BASE_DELAY_S = 0.6
MAX_DELAY_S = 30.0


class GeminiError(Exception):
    def __init__(self, message: str, status: int = 0, retries: int = 0, waited_s: float = 0.0):
        super().__init__(message)
        self.waited_s = waited_s
        self.status = status
        self.retries = retries


@dataclass
class GeminiReply:
    text: str
    tokens_in: int | None = None
    tokens_out: int | None = None
    retries: int = 0
    waited_s: float = 0.0
    statuses: list[int] = field(default_factory=list)  # non-2xx statuses seen before the final result


def _delay(attempt: int, retry_after: str | None) -> float:
    if retry_after:
        try:
            return min(max(float(retry_after), 0.0), MAX_DELAY_S)
        except ValueError:
            pass
    return min(BASE_DELAY_S * 2**attempt, MAX_DELAY_S)


def call_gemini(prompt: str, key: str, model: str, *, client: httpx.Client | None = None, sleep=time.sleep) -> GeminiReply:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    own = client is None
    client = client or httpx.Client(timeout=60)
    retries, waited, statuses = 0, 0.0, []
    try:
        for attempt in range(MAX_ATTEMPTS):
            try:
                res = client.post(
                    url,
                    headers={"x-goog-api-key": key},
                    json={"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}},
                )
            except httpx.TransportError as e:  # network error: treat like a temporary failure
                statuses.append(0)
                if attempt == MAX_ATTEMPTS - 1:
                    raise GeminiError(f"Gemini request failed (network: {type(e).__name__})", 0, retries, waited) from e
                d = _delay(attempt, None)
                sleep(d)
                waited += d
                retries += 1
                continue
            if res.status_code == 200:
                data = res.json()
                try:
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                except (KeyError, IndexError, TypeError):
                    text = None
                if not text:
                    raise GeminiError("empty model response", 200, retries)
                um = data.get("usageMetadata") or {}
                return GeminiReply(text, um.get("promptTokenCount"), um.get("candidatesTokenCount"), retries, waited, statuses)
            statuses.append(res.status_code)
            if res.status_code == 429 or res.status_code >= 500:
                if attempt == MAX_ATTEMPTS - 1:
                    raise GeminiError(f"Gemini request failed (HTTP {res.status_code}) after {retries} retries", res.status_code, retries, waited)
                d = _delay(attempt, res.headers.get("retry-after"))
                sleep(d)
                waited += d
                retries += 1
                continue
            raise GeminiError(f"Gemini request failed (HTTP {res.status_code})", res.status_code, retries, waited)
        raise GeminiError("Gemini request failed", 0, retries)
    finally:
        if own:
            client.close()
