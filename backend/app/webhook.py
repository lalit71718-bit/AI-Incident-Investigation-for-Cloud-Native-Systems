"""Alert webhook (Prometheus Alertmanager, payload version 4): groups firing alerts into one incident.

Pure functions only. The endpoint in main.py takes two kinds of keys: a telemetry connection key, for an incident of that company with its stored telemetry, and
the older server-wide AEGIS_WEBHOOK_TOKEN, for the original workspace without stored telemetry. Without the second one, only connection keys work."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from datetime import datetime, timedelta, timezone

from .core import LIMITS, TOO_LARGE, endless, parse_telemetry_text, redact, redact_items


def token() -> str | None:
    return os.environ.get("AEGIS_WEBHOOK_TOKEN") or None


def authorised(header: str) -> bool:
    expected = token()
    scheme, _, given = header.partition(" ")
    return bool(expected) and scheme.lower() == "bearer" and hmac.compare_digest(given.strip().encode(), expected.encode())


ORIGIN = "Alertmanager webhook"


def scope(first: str, connection: dict, now: datetime) -> dict:
    """The stored telemetry that belongs to an alert: from its start until now, in the environment of the connection. An alert without a usable start began now."""
    try:
        start = datetime.fromisoformat(first)
        start = start.astimezone(timezone.utc) if start.tzinfo else now
    except (ValueError, OverflowError):
        start = now
    start = max(min(start, now - timedelta(seconds=1)), now - timedelta(hours=5))  # an investigation reads at most 6 hours
    return {"startedAt": start, "endedAt": None, "environment": connection["environment"], "source": connection["data_class"]}


def _one_line(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


SEVERITIES = ("critical", "high", "medium", "low")  # as reported by a person or by the alert, never calculated by AEGIS
_WORDS = {"critical": "critical", "page": "critical", "high": "high", "error": "high", "major": "high", "medium": "medium", "warning": "medium", "minor": "medium", "low": "low", "info": "low"}


def severity(alerts: list[dict]) -> str | None:
    """The highest `severity` label of the firing alerts. None: no alert has one that is known."""
    found = {_WORDS.get(_one_line((a.get("labels") or {}).get("severity")).lower()) for a in alerts}
    return next((s for s in SEVERITIES if s in found), None)


def _service(labels: dict) -> str:
    return _one_line(labels.get("service") or labels.get("service_name") or labels.get("job") or "unknown")


def group_alerts(alerts: list[dict]) -> list[str]:
    """One line per (service, alert name): repeats are counted instead of listed. Lines are redacted and bounded."""
    groups: dict[tuple[str, str], dict] = {}
    for a in alerts:
        labels, notes = a.get("labels") or {}, a.get("annotations") or {}
        key = (_service(labels), _one_line(labels.get("alertname") or "alert"))
        g = groups.setdefault(key, {"n": 0, "summary": ""})
        g["n"] += 1
        g["summary"] = g["summary"] or _one_line(notes.get("summary") or notes.get("description"))
    lines = []
    for (svc, name), g in sorted(groups.items(), key=lambda kv: (-kv[1]["n"], kv[0])):
        times = f" (x{g['n']})" if g["n"] > 1 else ""
        text = f"{svc}: {name}{times}" + (f" - {g['summary']}" if g["summary"] else "")
        lines.append(redact(text)[: LIMITS["alertLen"]])
    return lines


def build_incident(payload, org_id: str = "") -> dict:
    """Returns {"ok": True, "incident", "received", "skipped"} or {"ok": False, "error"}."""
    if not isinstance(payload, dict) or not isinstance(payload.get("alerts"), list):
        return {"ok": False, "error": "Expected an Alertmanager webhook body with an 'alerts' array."}
    parts = [payload.get("commonLabels"), *(a.get(k) for a in payload["alerts"] if isinstance(a, dict) for k in ("labels", "annotations"))]
    if any(p and not isinstance(p, dict) for p in parts):
        return {"ok": False, "error": "Labels and annotations must be objects."}
    firing = [a for a in payload["alerts"] if isinstance(a, dict) and a.get("status", "firing") == "firing"]
    if not firing:
        return {"ok": True, "incident": None, "received": 0, "skipped": 0}
    lines = group_alerts(firing)
    starts = sorted(_one_line(a.get("startsAt")) for a in firing if a.get("startsAt"))
    first = starts[0] if starts else ""
    group_key = _one_line(payload.get("groupKey")) or "|".join(lines)
    ident = "am-" + hashlib.sha256(f"{org_id}|{group_key}|{first}".encode()).hexdigest()[:16]  # resends map to the same incident; two companies never do
    common = payload.get("commonLabels") or {}
    name = _one_line(common.get("alertname")) or _one_line((firing[0].get("labels") or {}).get("alertname")) or "Alert group"
    services = list(dict.fromkeys(_service(a.get("labels") or {}) for a in firing))
    title = redact(f"{name} ({len(firing)} alert(s), {len(services)} service(s))")[: LIMITS["title"]]
    # Optional extension: telemetry lines in the intake format, added by a relay. Alertmanager itself sends none.
    extra = "\n".join(l[: LIMITS["lineLen"]] for l in str(payload.get("telemetryText") or "").splitlines() if l.strip())
    items, skipped = parse_telemetry_text("\n".join(extra.splitlines()[: LIMITS["lines"]]))
    if endless(items):
        return {"ok": False, "error": TOO_LARGE}
    incident = {
        "id": ident,
        "title": title,
        "window": f"from {first}"[:60] if first else "alert window",
        "alerts": lines[: LIMITS["alerts"]],
        "telemetry": redact_items(items),
        "note": "Received from an Alertmanager webhook; no ground truth.",
    }
    return {"ok": True, "incident": incident, "received": len(firing), "skipped": skipped, "severity": severity(firing), "first": first}
