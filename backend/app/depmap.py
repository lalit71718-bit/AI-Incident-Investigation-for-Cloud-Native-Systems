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
_ANSI = re.compile(r"\x1b\[[0-9;]*m")  # colour codes stick to the level: "[31mERROR"
_LEVEL = re.compile(r"\b(DEBUG|INFO|WARN(?:ING)?|ERROR|FATAL|CRITICAL)\b", re.I)
_MEMORY = re.compile(r"\bOOM(?:Killed)?\b|out of memory", re.I)
_CRASH = re.compile(r"\bpanic:|segmentation fault|core dumped", re.I)
_RESTART = re.compile(r"\bcrash|\brestarted\b|\bexit(?:ed)?(?: with)? code [1-9]|\bkilled\b", re.I)  # only in events: a log line can talk about another service
_SOLVED = re.compile(r"\b(?:retry|retried)\b.*\bsucceeded|\brecovered\b", re.I)
_NOT_FOUND = re.compile(r"\b404\b")  # the caller asked for something that does not exist
_WAITING = re.compile(r"time[d-]?[ -]?out|deadline|refused|unavailable|unreachable|upstream|connection reset", re.I)
_TRAFFIC = re.compile(r"request|traffic|throughput|\brps\b|calls_per", re.I)
_BAD_COUNT = re.compile(r"error|fail|reject|drop|retr|slow|pending|queue|in_flight", re.I)  # fewer of these is good news
_PLANNED = re.compile(r"rolling restart|roll(?:ed )?out", re.I)
# Signs that a service has a problem of its own, whatever the services it calls are doing. A plain crash is not one: a service can also stop because
# something it needs is down.
OWN_FAULT = ("out of memory", "resource nearly full", "restarts")
_RPC = re.compile(r"([A-Za-z][\w.\-]*)/\w+")
_WHO = r"[\"'`]?([A-Za-z][\w.\-]*)[\"'`]?"
# How an error line names the service that it could not use. "connection from stock refused" is not one of them: there stock is the caller.
_LOG_TARGETS = (
    re.compile(r"\b(?:calling|call to|connect(?:ing|ion)? to|request to|reach(?:ing)?|(?:no )?(?:response|answer|reply) from|refused by|waiting for|upstream)\s+(?:service\s+)?" + _WHO, re.I),
    re.compile(r"(?<!from )(?<!client )(?<!caller )(?<![\w.\-])" + _WHO + r"(?::\d+)?\s+(?:(?:is|was)\s+)?(?:(?:connection|request|call)\s+)?(?:refused|reset|timed out|timeout|unavailable|unreachable|not reachable|not responding|did not (?:respond|answer)|"
               r"does not (?:respond|answer)|(?:answered|returned|responded)(?: with)?(?: http)?(?: status)? 5\d\d)\b", re.I),
)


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


def _log_target(text: str, known: dict[str, str], own: str) -> str | None:
    """The service in the data, other than the writer, that an error line says it could not use."""
    text = _ANSI.sub("", text)
    return next((to for rx in _LOG_TARGETS for m in rx.finditer(text) if (to := _target(m.group(1), known)) and to != own), None)


def infer_calls(items: list[dict]) -> list[dict]:
    known = {norm(i["service"]): i["service"] for i in items}
    edges: dict[tuple[str, str], dict] = {}
    for i in items:
        if i["kind"] == "span":
            m, failed = _RPC.search(i["text"]), "[error" in i["text"]
            to = _target(m.group(1), known) if m else None
        elif i["kind"] == "log" and trouble(i):
            to, failed = _log_target(i["text"], known, i["service"]), True
        else:
            continue
        if not to or to == i["service"]:
            continue
        e = edges.setdefault((i["service"], to), {"from": i["service"], "to": to, "calls": 0, "errors": 0, "maxMs": None})
        e["calls"] += 1
        e["errors"] += int(failed)
        if i["kind"] == "span" and i.get("value") is not None:
            e["maxMs"] = max(e["maxMs"] or 0, i["value"])
    return list(edges.values())


def normal_value(item: dict) -> float | None:
    """What the service showed without a fault: written in the text by the collector, or as a number next to it."""
    m = _NORMAL.search(item["text"])
    b = item.get("baseline")
    return float(m.group(1)) if m else float(b) if isinstance(b, (int, float)) and not isinstance(b, bool) else None


def usual_latency(items: list[dict]) -> dict[str, float]:
    """Normal latency of each service, so that a request of a service that is always slow is not called slow."""
    return {i["service"]: u for i in items if i["kind"] == "metric" and "latency" in i["text"] and (u := normal_value(i)) is not None}


def slower(now: float, usual: float) -> bool:
    """At least half as slow again and 100 ms more, or, for a fast service, five times and 50 ms more."""
    return now > max(1.5 * usual, usual + 100) or now > max(5 * usual, usual + 50)


def trouble(item: dict, usual_ms: float | None = None) -> str | None:
    """Why this one item counts as a sign of trouble on its own service, or None. usual_ms: the normal latency of that service, if known."""
    text, v = _ANSI.sub("", item["text"]), item.get("value")
    if item["kind"] == "event":
        return "out of memory" if _MEMORY.search(text) else "crash or restart" if (_RESTART.search(text) or _CRASH.search(text)) and not _PLANNED.search(text) else None
    if item["kind"] == "span":
        if "[error" in text and not _NOT_FOUND.search(text):
            return "failed request"
        return "slow request" if (v or 0) > max(1000, 2 * (usual_ms or 0)) else None
    if item["kind"] == "log":
        level = _LEVEL.search(text)
        if EXPORT_NOISE.search(text) or (level and level.group(1).upper() in ("DEBUG", "INFO")):
            return None  # "INFO timeout is set to 30 s" is not an error
        if level and level.group(1).upper().startswith("WARN") and _SOLVED.search(text):
            return None
        return "out of memory" if _MEMORY.search(text) else "crash or restart" if _CRASH.search(text) else "error log" if _BAD_LOG.search(text) else None
    if item["kind"] == "metric" and v is not None:
        usual = normal_value(item)
        if "latency" in text:
            if usual is None:
                return "high latency" if v > 1000 else None
            return "latency above normal" if slower(v, usual) else None
        if "error_rate" in text:
            limit = 0.02 if usual is None else 2 * usual + 0.01
            return ("error rate above normal" if usual is not None else "high error rate") if v > limit else None
        if re.search(r"(?:memory|cpu|disk)_percent", text) and v > max(80, (usual or 0) + 5):
            return "resource nearly full"
        if "restart_count" in text and v > (usual or 0):
            return "restarts"
        if usual is not None and usual >= 1 and v < 0.1 * usual and _TRAFFIC.search(text) and not _BAD_COUNT.search(text):
            return "traffic far below normal"
        # A metric with an unknown name: without this rule a queue of 9000 instead of 3 would pass as "no fault".
        if usual is not None and "percent" not in text and "restart_count" not in text and v > 5 * usual and v > usual + 10:
            return "value far above normal"
    return None


def only_waits(item: dict) -> bool:
    """An error line that says that something else did not answer."""
    return bool(_WAITING.search(item["text"]))


def names_other(item: dict, known: dict[str, str]) -> str | None:
    """The other service in the data that an error line speaks about: "calling stock failed" says more about stock than about the caller."""
    return _log_target(item["text"], known, item["service"]) if item["kind"] == "log" else None


def build_map(items: list[dict], dependencies: list[dict] | None = None) -> dict:
    measured = [d for d in (dependencies or []) if isinstance(d, dict) and d.get("from") and d.get("to") and d["from"] != d["to"]]
    calls = measured or infer_calls(items)
    edges = [
        {"from": d["from"], "to": d["to"], "calls": int(d.get("calls") or 0), "errors": int(d.get("errors") or 0), "maxMs": d.get("maxMs")}
        for d in calls if norm(d["from"]) not in _TOOLING and norm(d["to"]) not in _TOOLING
    ]
    names = dict.fromkeys([i["service"] for i in items] + [s for e in edges for s in (e["from"], e["to"])])
    nodes, usual = {}, usual_latency(items)
    for name in names:
        if norm(name) in _TOOLING:
            continue
        mine = [i for i in items if i["service"] == name]
        reasons: dict[str, int] = {}
        ids = []
        for i in mine:
            if why := trouble(i, usual.get(name)):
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
            "changed": any(i["kind"] == "event" and not trouble(i) for i in mine),  # a crash is a sign of trouble, not a change
        }
    bad = {n for n, v in nodes.items() if v["status"] == "trouble"}
    calls_out = {n: {e["to"] for e in edges if e["from"] == n} for n in nodes}
    linked = {s for e in edges for s in (e["from"], e["to"])}
    deepest = sorted(n for n in bad & linked if not (calls_out[n] & bad)) if measured else []
    return {"source": "measured" if measured else ("inferred" if edges else "none"), "nodes": list(nodes.values()), "edges": edges, "deepest": deepest}


def blamed(name: str, service_map: dict) -> list[str]:
    """Services in trouble that this one calls, so it may only be waiting for them. Known only when the calls were measured."""
    if service_map["source"] != "measured":
        return []
    bad = {n["service"] for n in service_map["nodes"] if n["status"] == "trouble"}
    return sorted({e["to"] for e in service_map["edges"] if e["from"] == name and e["to"] in bad})


def own_signs(node: dict) -> list[str]:
    return [r for r in node["reasons"] if r.startswith(OWN_FAULT)] + (["a recent change"] if node["changed"] else [])
