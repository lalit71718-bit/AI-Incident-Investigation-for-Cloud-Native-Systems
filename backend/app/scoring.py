"""Pure scoring helpers (port of lib/score.ts) plus citation-validity."""
from __future__ import annotations

import re
import statistics


def norm_service(s: str) -> str:
    return re.sub(r"service$", "", re.sub(r"[\s_-]+", "", s.lower()))


def rank_of(predicted: list[str], truth: str) -> int | None:
    t = norm_service(truth)
    for i, p in enumerate(predicted):
        if norm_service(p) == t:
            return i + 1
    return None  # miss


def summarize(runs: list[dict]) -> dict:
    n = len(runs)
    if not n:
        return {"n": 0, "failed": 0, "top1": None, "top3": None, "medianMs": None, "tokensInPerIncident": None, "tokensOutPerIncident": None, "tokensThinkingPerIncident": None}

    def mean(xs):
        return sum(xs) / len(xs) if xs else None

    ranks = [r["rank"] for r in runs]
    return {
        "n": n,
        "failed": sum(1 for r in runs if r.get("error")),
        "top1": sum(1 for x in ranks if x is not None and x <= 1) / n,  # failures and misses count against the system
        "top3": sum(1 for x in ranks if x is not None and x <= 3) / n,
        "medianMs": statistics.median([r["ms"] for r in runs]),
        "tokensInPerIncident": mean([r["tokensIn"] for r in runs if r.get("tokensIn") is not None]),
        "tokensOutPerIncident": mean([r["tokensOut"] for r in runs if r.get("tokensOut") is not None]),
        "tokensThinkingPerIncident": mean([r["tokensThinking"] for r in runs if r.get("tokensThinking") is not None]),  # None: not reported
    }


def cost_per_incident(s: dict, price_in: float | None, price_out: float | None) -> float | None:
    """Only when the user supplied prices (USD per million tokens); never guessed. Thinking tokens are billed as output; they are not part of tokensOut."""
    if price_in is None or price_out is None or s["tokensInPerIncident"] is None:
        return None
    return (s["tokensInPerIncident"] * price_in + ((s["tokensOutPerIncident"] or 0) + (s.get("tokensThinkingPerIncident") or 0)) * price_out) / 1e6


def citation_validity(hypothesis_lists: list[list[dict]]) -> dict:
    """Share of cited evidence references that exist in the telemetry and match the cited service, and share of hypotheses whose
    citations ALL verify. Existence-level only: it does not prove an item supports the claim."""
    refs = verified = hyps = full = 0
    for hl in hypothesis_lists:
        for h in hl:
            hyps += 1
            ev = h.get("evidence", [])
            refs += len(ev)
            verified += sum(1 for e in ev if e.get("verified"))
            full += 1 if ev and all(e.get("verified") for e in ev) else 0
    return {"refs": refs, "verified": verified, "rate": (verified / refs) if refs else None, "hypotheses": hyps, "fullyVerified": full}
