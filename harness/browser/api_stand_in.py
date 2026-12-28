"""The API with a stand-in for Gemini, only for the part `opinion` of check.mjs. No key is needed and no request leaves the computer.
The answers are written below, not by a model: this checks the page and the program, and says nothing about how good Gemini is.
Usage: DATABASE_URL=... python harness/browser/api_stand_in.py PORT"""
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

import httpx
import uvicorn

os.environ["GEMINI_API_KEY"] = "stand-in-no-real-key"
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app import opinion  # noqa: E402
from app.gemini import call_gemini  # noqa: E402

MODEL, asked = "stand-in-for-tests", Counter()


def answer(request: httpx.Request) -> httpx.Response:
    """The questions about one run get, in this order: a good answer, one that disagrees and invents, HTTP 429 until AEGIS gives up, no JSON, and a good one again."""
    prompt = json.loads(request.content)["contents"][0]["parts"][0]["text"]
    now = lambda letter, service: re.findall(rf"^({letter}\d+): {service} \| DURING THE INCIDENT", prompt, re.M)  # noqa: E731
    pay, order = [*now("S", "payment-service"), *now("L", "payment-service")], now("S", "order-service")
    good = {"answer": "cause", "causes": [{"service": "payment-service", "failure": "errors", "confidence": "high", "explanation": "payment-service answers with errors itself. The services before it fail only because they need it.", "evidence": pay}],
            "summary": "The payment service began to fail. Customers could not finish some orders.", "evidence": [*pay[:1], *order], "doubts": [{"text": "The measurements do not say why the payment service fails.", "evidence": []}, {"text": "payment-service had 0 server errors.", "evidence": now("Q", "payment-service")}], "nextCheck": "Read the newest error lines of payment-service."}
    other = good | {"causes": [{"service": "order-service", "failure": "slow", "confidence": "medium", "explanation": "order-service needs 4711 ms for a request.", "evidence": [*order, "S999"]}], "summary": "The order service is slow.", "evidence": order, "doubts": []}
    n = asked[prompt]
    if n == 2:
        time.sleep(0.05)
        asked["429"] += 1
        if asked["429"] == 4:
            asked[prompt] += 1
        return httpx.Response(429)
    asked[prompt] += 1
    time.sleep(1)
    text = [json.dumps(good), json.dumps(other), "", "This is no JSON.", json.dumps(good)][min(n, 4)]
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}], "modelVersion": MODEL, "usageMetadata": {"promptTokenCount": len(prompt) // 4, "candidatesTokenCount": len(text) // 4, "thoughtsTokenCount": 640, "totalTokenCount": len(prompt) // 4 + len(text) // 4 + 640}})


opinion.call_gemini = lambda prompt, key, model, **k: call_gemini(prompt, key, model, client=httpx.Client(transport=httpx.MockTransport(answer)), sleep=lambda s: None, **k)

if __name__ == "__main__":
    uvicorn.run("app.main:app", port=int(sys.argv[1]), log_level="warning")
