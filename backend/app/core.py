"""Pure pipeline logic (no I/O): redaction, citation verifier, offline analyzer, intake parsing,
decision gate and recovery check. Python port of the TypeScript lib/ used by the Next.js prototype."""
from __future__ import annotations

import re
from typing import Any

Item = dict[str, Any]  # {id, kind, service, ts, text, value?}

# ---------- redaction ----------
_RULES = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----)?"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}"), "[REDACTED_JWT]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]+"), "Bearer [REDACTED]"),
    # credentials inside a connection string; must run before the email rule, which would otherwise eat "password@host"
    (re.compile(r"\b([a-z][a-z0-9+.\-]*://)[^\s/:@]+:[^\s/@]+@", re.I), r"\1[REDACTED]@"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), "[REDACTED_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED_KEY]"),
    (re.compile(r"""(?<![A-Za-z])((?:password|passwd|pwd|secret|token|api[_-]?key)["']?\s*[=:]\s*["']?)(?!\[REDACTED)[^\s"',;&]{4,}""", re.I), r"\1[REDACTED]"),
    (re.compile(r"\b(?:sk|pk|api|key)_[A-Za-z0-9_]{8,}", re.I), "[REDACTED_KEY]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[REDACTED_EMAIL]"),
]


def redact(text: str) -> str:
    for rx, rep in _RULES:
        text = rx.sub(rep, text)
    return text


def redact_items(items: list[Item]) -> list[Item]:
    return [{**i, "text": redact(i["text"])} for i in items]


# ---------- citation verifier (plain code, not the model) ----------
def verify_evidence(refs: list[dict], items: list[Item]) -> list[dict]:
    by_id = {i["id"]: i for i in items}
    out = []
    for r in refs:
        rid = r.get("id") if isinstance(r, dict) else None
        item = by_id.get(rid) if isinstance(rid, str) else None
        if item is None:
            out.append({**r, "verified": False, "reason": "cited item does not exist in collected telemetry"})
        elif r.get("service") and r["service"] != item["service"]:
            out.append({**r, "verified": False, "reason": f"cited service {r['service']} does not match {item['service']}", "item": item})
        else:
            out.append({**r, "service": item["service"], "verified": True, "item": item})
    return out


def finalize(raw: list[dict], items: list[Item]) -> list[dict]:
    res = []
    for h in raw:
        evidence = verify_evidence([e for e in (h.get("evidence") or []) if isinstance(e, dict)], items)
        ok = len(evidence) > 0 and all(e["verified"] for e in evidence)
        none = len(evidence) == 0 or all(not e["verified"] for e in evidence)
        conf = h.get("confidence") if h.get("confidence") in ("low", "medium", "high") else "low"
        res.append(
            {
                "title": str(h.get("title", "")),
                "service": str(h.get("service", "")),
                "confidence": conf if ok else "low",
                "rationale": str(h.get("rationale", "")),
                "evidence": evidence,
                # "confirmed-by-verifier" means only that every citation exists; a human still confirms the diagnosis.
                "status": "confirmed-by-verifier" if ok else ("unsupported" if none else "hypothesis"),
            }
        )
    return res


# ---------- offline analyzer ----------
_ERRLOG = re.compile(r"ERROR|WARN|OOM|slow", re.I)


def offline_hypotheses(items: list[Item]) -> list[dict]:
    services = list(dict.fromkeys(i["service"] for i in items))

    def score(svc: str) -> float:
        s = 0.0
        for i in (x for x in items if x["service"] == svc):
            v = i.get("value") or 0
            if i["kind"] == "log" and _ERRLOG.search(i["text"]):
                s += 1
            if i["kind"] == "span":
                s += min(v / 1000, 3)
            if i["kind"] == "metric" and re.search(r"memory_percent|restart_count|cpu_percent", i["text"]) and v > 80:
                s += 3
            if i["kind"] == "metric" and "latency" in i["text"]:
                # With a no-fault control value, only the excess over what the service normally shows counts.
                excess = max(0, v - i["baseline"]) if isinstance(i.get("baseline"), (int, float)) else v
                s += min(excess / 1500, 2)
            if i["kind"] == "metric" and "error_rate" in i["text"] and isinstance(i.get("baseline"), (int, float)):
                if v > 2 * i["baseline"] + 0.01:
                    s += 1.5
            if i["kind"] == "event":
                s += 2
        return s

    ranked = sorted(((s, score(s)) for s in services if s != "frontend"), key=lambda r: -r[1])[:3]
    out = []
    for idx, (svc, _) in enumerate(ranked):
        picks = [
            i
            for i in items
            if i["service"] == svc
            and (
                i["kind"] == "event"
                or (i["kind"] == "log" and _ERRLOG.search(i["text"]))
                or (i["kind"] == "span" and (i.get("value") or 0) > 1000)
                or (i["kind"] == "metric" and (i.get("value") or 0) > 80)
            )
        ]
        picks.sort(key=lambda i: 0 if i["kind"] == "event" else 1)  # recent changes first
        out.append(
            {
                "title": f"Fault most likely originates in {svc}" if idx == 0 else f"{svc} is affected, possibly a downstream symptom",
                "service": svc,
                "confidence": "medium" if idx == 0 else "low",
                "rationale": "Highest combined signal from its own error/warn logs, slow spans, resource metrics and recent change events."
                if idx == 0
                else "Shows symptoms but fewer independent signals than the top-ranked service.",
                "evidence": [{"id": p["id"], "service": p["service"]} for p in picks[:4]],
            }
        )
    return out


# ---------- intake ----------
LIMITS = {"title": 120, "alerts": 10, "alertLen": 200, "lines": 200, "lineLen": 500}
_LINE = re.compile(r"^(?:(\d{1,2}:\d{2}(?::\d{2})?)\s+)?\[(log|metric|span|event)\]\s+([A-Za-z0-9._-]+):\s*(.+)$", re.I)
_VALUE = re.compile(r"^(.*?)\s*=\s*(-?\d+(?:\.\d+)?)\s*$")
_PREFIX = {"log": "l", "metric": "m", "span": "s", "event": "e"}


def parse_telemetry_text(text: str) -> tuple[list[Item], int]:
    counts: dict[str, int] = {}
    items: list[Item] = []
    skipped = 0
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _LINE.match(line)
        if not m:
            skipped += 1
            continue
        kind = m.group(2).lower()
        body = m.group(4).strip()
        value = None
        v = _VALUE.match(body)
        if v:
            body, value = v.group(1).strip(), float(v.group(2))
        counts[kind] = counts.get(kind, 0) + 1
        ts = m.group(1) or "00:00:00"
        if len(ts) <= 5 and m.group(1):
            ts += ":00"
        item: Item = {"id": f"{_PREFIX[kind]}{counts[kind]}", "kind": kind, "service": m.group(3).lower(), "ts": ts, "text": body}
        if value is not None:
            item["value"] = value
        items.append(item)
    return items, skipped


def validate_intake(title: Any, alerts: Any, telemetry_text: Any, window: Any = None) -> dict:
    t = title.strip() if isinstance(title, str) else ""
    if not t:
        return {"ok": False, "error": "A title is required."}
    if len(t) > LIMITS["title"]:
        return {"ok": False, "error": f"Title must be at most {LIMITS['title']} characters."}
    src = alerts if isinstance(alerts, list) else (alerts.splitlines() if isinstance(alerts, str) else [])
    al = [a.strip() for a in src if isinstance(a, str) and a.strip()]
    if not al:
        return {"ok": False, "error": "At least one alert line is required."}
    if len(al) > LIMITS["alerts"]:
        return {"ok": False, "error": f"At most {LIMITS['alerts']} alerts."}
    if any(len(a) > LIMITS["alertLen"] for a in al):
        return {"ok": False, "error": f"Each alert must be at most {LIMITS['alertLen']} characters."}
    text = telemetry_text if isinstance(telemetry_text, str) else ""
    lines = [l for l in text.splitlines() if l.strip()]
    if len(lines) > LIMITS["lines"]:
        return {"ok": False, "error": f"At most {LIMITS['lines']} telemetry lines."}
    if any(len(l) > LIMITS["lineLen"] for l in lines):
        return {"ok": False, "error": f"Each telemetry line must be at most {LIMITS['lineLen']} characters."}
    items, skipped = parse_telemetry_text(text)
    w = window.strip()[:60] if isinstance(window, str) and window.strip() else "user-supplied window"
    return {"ok": True, "title": t, "window": w, "alerts": al, "telemetry": items, "skipped": skipped}


# ---------- decision gate ----------
def gate_state(actions: list[str]) -> str:
    state = "no-diagnosis"
    m = {"investigation_run": "no-diagnosis", "confirm": "confirmed", "correct": "corrected", "reject": "rejected", "approve": "approved", "block": "blocked"}
    for a in actions:
        state = m.get(a, state)
    return state


def check_transition(state: str, action: str) -> str | None:
    if action in ("approve", "block"):
        if state in ("confirmed", "corrected"):
            return None
        if state in ("approved", "blocked"):
            return f"This proposal was already {state}."
        return "Approval needs a confirmed or corrected diagnosis first."
    if action in ("confirm", "reject", "correct"):
        return "A dry run was already approved; run a new investigation to decide again." if state == "approved" else None
    if action == "recovery_check":
        return None if state == "approved" else "A recovery check needs an approved action."
    return None


# ---------- recovery check ----------
def _stats(items: list[Item], service: str) -> dict:
    mine = [i for i in items if i["service"] == service]
    lat = [i["value"] for i in mine if (i["kind"] == "span" or (i["kind"] == "metric" and "latency" in i["text"].lower())) and isinstance(i.get("value"), (int, float))]
    errs = sum(1 for i in mine if i["kind"] == "log" and re.search(r"ERROR|WARN|OOM", i["text"], re.I))
    return {"errorLogs": errs, "maxLatencyMs": max(lat) if lat else None}


def compare_recovery(before: list[Item], after: list[Item], service: str) -> dict:
    b, a = _stats(before, service), _stats(after, service)
    base = {"service": service, "before": b, "after": a}
    if not any(i["service"] == service for i in after):
        return {**base, "verdict": "inconclusive", "reason": f"No post-change telemetry for {service}; nothing to compare."}
    if b["errorLogs"] == 0 and b["maxLatencyMs"] is None:
        return {**base, "verdict": "inconclusive", "reason": "The earlier window had no error or latency signal for this service."}
    lat_drop = b["maxLatencyMs"] is None or a["maxLatencyMs"] is None or a["maxLatencyMs"] <= b["maxLatencyMs"] * 0.5
    err_gone = a["errorLogs"] < b["errorLogs"] or b["errorLogs"] == 0
    if a["errorLogs"] == 0 and lat_drop:
        return {**base, "verdict": "recovered", "reason": "No error logs and latency at most half of the earlier peak."}
    if err_gone and lat_drop and a["errorLogs"] <= b["errorLogs"] / 2:
        return {**base, "verdict": "recovered", "reason": "Error logs at least halved and latency at most half of the earlier peak."}
    return {**base, "verdict": "not-recovered", "reason": "Error logs or latency did not drop enough compared with the earlier window."}


# ---------- data quality (empty / partial telemetry) ----------
def assess_data(items: list[Item]) -> dict:
    kinds = {k: sum(1 for i in items if i["kind"] == k) for k in ("log", "metric", "span", "event")}
    missing = [k for k, n in kinds.items() if n == 0]
    return {"total": len(items), "kinds": kinds, "missing": missing, "services": len({i["service"] for i in items})}
