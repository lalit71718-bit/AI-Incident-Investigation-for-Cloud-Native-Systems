"""Service map: who calls whom, which services show trouble, and how deep the trouble goes. Plain code, no model.

Calls come from two places, and the result says which:
- measured: caller/callee pairs the collector read from trace parent links (incident["dependencies"]);
- inferred: a service's own span or error log that names another service, for older incidents without measured pairs.
The "deepest" services are a hint for the engineer, not a diagnosis: they show trouble and none of the services they call does.
The hint is given only for measured calls: inferred ones miss too many links to say where the trouble stops."""
from __future__ import annotations

import re

# Tools that watch the system, and flagd, which our lab uses to inject faults and nearly every demo service calls.
# They are not part of the shopping request path, so they are left off the map.
_TOOLING = {"flagd", "otelcollector", "jaeger", "prometheus", "grafana", "opensearch", "telemetrydocs"}
# Failing to EXPORT telemetry is a monitoring problem, not a sign that the service itself is broken.
EXPORT_NOISE = re.compile(r"otel-collector|export(?:er)? .*time(?:d )?out|exporter timed out|failed to (?:export|upload)|(?:traces|logs|metrics) export|HttpExporter|PeriodicMetricReader", re.I)
_BAD_LOG = re.compile(r"\b(?:ERROR|FATAL|CRITICAL)\b|exception|out of memory|OOM|unavailable|refused|timed? ?out", re.I)
_NORMAL = re.compile(r"\(normal: (-?[\d.]+)\)")
_RPC = re.compile(r"([A-Za-z][\w.\-]*)/\w+")
_LOG_TARGET = re.compile(r"\b(?:calling|call to|connect(?:ing)? to|request to)\s+([A-Za-z][\w.\-]*)", re.I)


def norm(name: str) -> str:
    """payment, paymentservice, PaymentService and payment-service are the same service."""
    n = re.sub(r"[^a-z0-9]", "", str(name).lower())
    return n[:-7] if n.endswith("service") and len(n) > 7 else n


def _target(token: str, known: dict[str, str]) -> str | None:
    """'oteldemo.PaymentService' -> payment; 'flagd.evaluation.v2.Service' -> flagd. Only services that are in the data count."""
    parts = token.split(".")
    for p in (parts[-1], parts[0], token):
        if (hit := known.get(norm(p))):
            return hit
    return None


def infer_calls(items: list[dict]) -> list[dict]:
    known = {norm(i["service"]): i["service"] for i in items}
    edges: dict[tuple[str, str], dict] = {}
    for i in items:
        if i["kind"] == "span":
            m, failed = _RPC.search(i["text"]), "[error" in i["text"]
        elif i["kind"] == "log" and _BAD_LOG.search(i["text"]) and not EXPORT_NOISE.search(i["text"]):
            m, failed = _LOG_TARGET.search(i["text"]), True
        else:
            continue
        to = _target(m.group(1), known) if m else None
        if not to or to == i["service"]:
            continue
        e = edges.setdefault((i["service"], to), {"from": i["service"], "to": to, "calls": 0, "errors": 0, "maxMs": None})
        e["calls"] += 1
        e["errors"] += int(failed)
        if i["kind"] == "span" and i.get("value") is not None:
            e["maxMs"] = max(e["maxMs"] or 0, i["value"])
    return list(edges.values())


def trouble(item: dict) -> str | None:
    """Why this one item counts as a sign of trouble on its own service, or None."""
    text, v = item["text"], item.get("value")
    if item["kind"] == "span":
        if "[error" in text:
            return "failed request"
        return "slow request" if (v or 0) > 1000 else None
    if item["kind"] == "log":
        return "error log" if _BAD_LOG.search(text) and not EXPORT_NOISE.search(text) else None
    if item["kind"] == "metric" and v is not None:
        m = _NORMAL.search(text)
        usual = float(m.group(1)) if m else None
        if "latency" in text:
            limit = 1000 if usual is None else max(2 * usual, usual + 200)
            return ("latency above normal" if usual is not None else "high latency") if v > limit else None
        if "error_rate" in text:
            limit = 0.02 if usual is None else 2 * usual + 0.01
            return ("error rate above normal" if usual is not None else "high error rate") if v > limit else None
        if re.search(r"(?:memory|cpu)_percent", text) and v > 80:
            return "resource nearly full"
        if "restart_count" in text and v > 0:
            return "restarts"
    return None


def build_map(items: list[dict], dependencies: list[dict] | None = None) -> dict:
    measured = [d for d in (dependencies or []) if isinstance(d, dict) and d.get("from") and d.get("to") and d["from"] != d["to"]]
    calls = measured or infer_calls(items)
    edges = [
        {"from": d["from"], "to": d["to"], "calls": int(d.get("calls") or 0), "errors": int(d.get("errors") or 0), "maxMs": d.get("maxMs")}
        for d in calls if norm(d["from"]) not in _TOOLING and norm(d["to"]) not in _TOOLING
    ]
    names = dict.fromkeys([i["service"] for i in items] + [s for e in edges for s in (e["from"], e["to"])])
    nodes = {}
    for name in names:
        if norm(name) in _TOOLING:
            continue
        mine = [i for i in items if i["service"] == name]
        reasons: dict[str, int] = {}
        ids = []
        for i in mine:
            if why := trouble(i):
                reasons[why] = reasons.get(why, 0) + 1
                ids.append(i["id"])
        failed_calls = sum(e["errors"] for e in edges if e["to"] == name)
        if failed_calls:
            reasons["failed calls from other services"] = failed_calls
        nodes[name] = {
            "service": name,
            "status": "trouble" if reasons else ("ok" if mine else "no-data"),
            "reasons": [f"{k} (x{n})" if n > 1 else k for k, n in reasons.items()],
            "evidence": ids[:6],
            "changed": any(i["kind"] == "event" for i in mine),
        }
    bad = {n for n, v in nodes.items() if v["status"] == "trouble"}
    calls_out = {n: {e["to"] for e in edges if e["from"] == n} for n in nodes}
    linked = {s for e in edges for s in (e["from"], e["to"])}
    deepest = sorted(n for n in bad & linked if not (calls_out[n] & bad)) if measured else []
    return {"source": "measured" if measured else ("inferred" if edges else "none"), "nodes": list(nodes.values()), "edges": edges, "deepest": deepest}
