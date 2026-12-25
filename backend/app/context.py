"""Context control: decide what telemetry actually goes to the model, and report what was cut.
Citations are still checked against the full redacted window, so a dropped item can never become a verified claim by accident."""
from __future__ import annotations

import os
import re

from .depmap import EXPORT_NOISE

MAX_TEXT = 300
_SEVERE = re.compile(r"ERROR|WARN|OOM|exception|timeout|refused|exit code|slow", re.I)
_DIGITS = re.compile(r"\d+")


def max_items() -> int:
    try:
        return max(5, int(os.environ.get("AEGIS_MAX_CONTEXT_ITEMS", "120")))
    except ValueError:
        return 120


def signal(i: dict) -> float:
    v = i.get("value") or 0
    if i["kind"] == "event":
        return 5.0
    if i["kind"] == "log":
        if EXPORT_NOISE.search(i["text"]):
            return 0.4  # the monitoring pipeline failing to export is not a symptom of the incident
        return 3.0 if _SEVERE.search(i["text"]) else 0.3
    if i["kind"] == "span":
        return 1.0 + min(v / 1000, 3)
    if i["kind"] == "metric":
        return 2.0 if (v > 80 or "latency" in i["text"].lower() or "error_rate" in i["text"] or "restart" in i["text"].lower()) else 0.5
    return 0.1


def select_context(items: list[dict], limit: int | None = None) -> tuple[list[dict], dict]:
    limit = limit or max_items()
    chars_before = sum(len(i["text"]) for i in items)
    # 1) collapse repeated log lines that differ only in numbers; keep the first id and say how many were merged
    seen: dict[tuple, int] = {}
    order: list[dict] = []
    for i in items:
        if i["kind"] == "log":
            key = (i["service"], _DIGITS.sub("#", i["text"]))
            if key in seen:
                order[seen[key]]["_merged"] = order[seen[key]].get("_merged", 1) + 1
                continue
            seen[key] = len(order)
        order.append(dict(i))
    collapsed = len(items) - len(order)
    # 2) if still over budget keep the highest-signal items, then restore original order
    dropped = 0
    if len(order) > limit:
        keep = {id(x) for x in sorted(order, key=lambda x: -signal(x))[:limit]}
        dropped = len(order) - limit
        order = [x for x in order if id(x) in keep]
    out = []
    for x in order:
        merged = x.pop("_merged", 1)
        text = x["text"][:MAX_TEXT] + ("…" if len(x["text"]) > MAX_TEXT else "")
        if merged > 1:
            text += f" (x{merged} similar lines)"
        out.append({**x, "text": text})
    stats = {
        "itemsIn": len(items), "itemsSent": len(out), "collapsed": collapsed, "dropped": dropped,
        "charsBefore": chars_before, "charsAfter": sum(len(i["text"]) for i in out), "limit": limit,
    }
    return out, stats
