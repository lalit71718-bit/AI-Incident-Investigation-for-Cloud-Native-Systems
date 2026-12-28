"""Pure pipeline logic (no I/O): redaction, citation verifier, offline analyzer, intake parsing,
decision gate and recovery check. Python port of the TypeScript lib/ used by the Next.js prototype."""
from __future__ import annotations

import math
import re
from typing import Any

from .depmap import OWN_FAULT, blamed, build_map, names_other, norm, normal_value, only_waits, own_signs, slower, trouble, usual_latency

Item = dict[str, Any]  # {id, kind, service, ts, text, value?}

# ---------- redaction ----------
# Every rule must need time in proportion to the length of the text: the text comes from outside and can be made to be slow.
# tests/test_core.py checks that. A rule such as \w+@ is not: without an "@" it starts again at every letter.
_KEY_BEGIN = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_KEY_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY-----")
_JWT = re.compile(r"\beyJ([\w-]*+)(\.[\w-]{8,}\.[\w-]{8,})?")
_DOMAIN = re.compile(r"@[\w-]+\.[\w.-]+")
_MAILBOX = re.compile(r"[\w.+-]")
_RULES = [
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]+"), "Bearer [REDACTED]"),
    # credentials inside a connection string; must run before the email rule, which would otherwise eat "password@host"
    (re.compile(r"(?<=[a-z0-9+.\-]://)[^\s/:@]+:[^\s/@]+@", re.I), "[REDACTED]@"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), "[REDACTED_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "[REDACTED_KEY]"),
    (re.compile(r"\baegis_it_[A-Za-z0-9_\-]{20,}"), "[REDACTED_KEY]"),  # our own telemetry keys
    (re.compile(r"""(?<![A-Za-z])((?:password|passwd|pwd|secret|token|api[_-]?key)["']?\s*[=:]\s*["']?)(?!\[REDACTED)[^\s"',;&]{4,}""", re.I), r"\1[REDACTED]"),
    (re.compile(r"\b(?:sk|pk|api|key)_[A-Za-z0-9_]{8,}", re.I), "[REDACTED_KEY]"),
]


def _private_keys(text: str) -> str:
    """From BEGIN to the next END. Without an END only the BEGIN line is replaced."""
    out, done, ends = [], 0, True
    for m in _KEY_BEGIN.finditer(text):
        if m.start() < done:
            continue
        end = _KEY_END.search(text, m.end()) if ends else None
        ends = end is not None
        out += [text[done:m.start()], "[REDACTED_PRIVATE_KEY]"]
        done = end.end() if end else m.end()
    return "".join(out) + text[done:]


def _emails(text: str) -> str:
    """Looks for the domain first and then goes back over the name in front of it."""
    out, done = [], 0
    for m in _DOMAIN.finditer(text):
        start = m.start()
        while start > done and _MAILBOX.match(text, start - 1):
            start -= 1
        if start < m.start():
            out += [text[done:start], "[REDACTED_EMAIL]"]
            done = m.end()
    return "".join(out) + text[done:]


def redact(text: str) -> str:
    if "-----BEGIN " in text:
        text = _private_keys(text)
    if "eyJ" in text:
        text = _JWT.sub(lambda m: "[REDACTED_JWT]" if m[2] and len(m[1]) >= 8 else m[0], text)
    for rx, rep in _RULES:
        text = rx.sub(rep, text)
    return _emails(text) if "@" in text else text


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


def merge_same_service(hyps: list[dict]) -> list[dict]:
    """One answer per service, at the place of its first one. Nothing is lost: the later cause goes into the text and all citations stay, invented
    ones included, so the status is as careful as for one answer with these citations."""
    out: dict[str, dict] = {}
    for n, h in enumerate(hyps):
        first = out.setdefault(norm(h["service"]) or f"#{n}", h)
        if first is h:
            continue
        first["rationale"] = " ".join(x for x in (first["rationale"], f"Also named for this service: {h['title']}.", h["rationale"]) if x)
        first["evidence"] = first["evidence"] + [e for e in h["evidence"] if e not in first["evidence"]]
        good = [e["verified"] for e in first["evidence"]]
        first["status"] = "confirmed-by-verifier" if good and all(good) else "hypothesis" if any(good) else "unsupported"
        if first["status"] != "confirmed-by-verifier":
            first["confidence"] = "low"
    return list(out.values())


# ---------- offline analyzer ----------
_CAPS = {"error log": 3.0, "failed request": 2.0, "slow request": 3.0}


def _strength(item: Item, why: str, usual_ms: float | None) -> float:
    v = item.get("value") or 0
    if why == "slow request":
        return (v - (usual_ms or 0)) / 1000
    if why in ("latency above normal", "high latency"):
        usual = normal_value(item) or 0
        return min((v - usual) / 1500, 2) + (1 if usual and v > 5 * usual else 0)  # a fast service can be in trouble without being slow in seconds
    return {"out of memory": 6.0, "crash or restart": 5.0, "restarts": 4.0, "resource nearly full": 3.0, "failed request": 0.5}.get(why, 1.5 if "error rate" in why else 1.0)


def offline_hypotheses(items: list[Item], service_map: dict | None = None) -> list[dict]:
    """Rule-based ranking. Only services with a sign of trouble are named; an empty list means that there is none."""
    service_map = service_map or build_map(items)
    usual = usual_latency(items)
    nodes = {n["service"]: n for n in service_map["nodes"]}
    known = {norm(n): n for n in nodes}
    if not any(n["status"] == "trouble" for n in nodes.values()):
        return []

    def waiting(name: str) -> bool:
        """It calls a service in trouble, and everything it shows can be explained by that."""
        errs = [i for i in items if i["service"] == name and trouble(i, usual.get(name)) == "error log"]
        return bool(blamed(name, service_map)) and not own_signs(nodes[name]) and all(only_waits(i) or names_other(i, known) for i in errs)

    scores: dict[str, float] = {}

    def rate(name: str) -> float:
        if name in scores:
            return scores[name]
        scores[name] = 0.0  # ends a circle of services that call each other
        node, by_reason = nodes[name], {}
        for i in items:
            if i["service"] == name and (why := trouble(i, usual.get(name))):
                by_reason[why] = by_reason.get(why, 0) + _strength(i, why, usual.get(name)) * (0.25 if why == "error log" and names_other(i, known) else 1)
        s = sum(min(v, _CAPS.get(k, 8.0)) for k, v in by_reason.items())
        if any(e["to"] == name and e["errors"] for e in service_map["edges"]):
            s += 2
        if node["changed"]:
            s += 2 if s else 0.4  # a change matters most where something is wrong
        # What a waiting caller shows also speaks against the services it waits for, shared between them.
        for caller in sorted({e["from"] for e in service_map["edges"] if e["to"] == name} - {name}):
            if caller in nodes and name in (waits := blamed(caller, service_map)) and waiting(caller):
                s += rate(caller) / len(waits)
        # It may only be waiting for a service it calls.
        scores[name] = s / 2 if blamed(name, service_map) and not own_signs(node) else s
        return scores[name]

    # The web front shows every fault behind it, so it is named only with a fault of its own.
    named = [n for n, x in nodes.items() if n != "frontend" or any(r.startswith((*OWN_FAULT, "crash")) for r in x["reasons"])]
    ranked = sorted(((n, rate(n)) for n in named), key=lambda r: -r[1])[:3]
    out = []
    for idx, (name, score) in enumerate(r for r in ranked if r[1] > 0):
        node = nodes[name]
        picks = [i for i in items if i["service"] == name and (i["kind"] == "event" or trouble(i, usual.get(name)))]
        if not picks:  # it sent nothing itself: what its callers saw is the evidence
            callers = {e["from"] for e in service_map["edges"] if e["to"] == name and e["errors"]}
            picks = [i for i in items if i["service"] in callers and trouble(i, usual.get(i["service"]))]
        picks.sort(key=lambda i: 0 if i["kind"] == "event" else 1)  # crashes and changes first
        waits = blamed(name, service_map)
        why = ", ".join(node["reasons"]) or "a recent change, but no sign of trouble"
        out.append(
            {
                "title": f"Fault most likely originates in {name}" if idx == 0 else f"{name} is affected, possibly a downstream symptom",
                "service": name,
                "confidence": "medium" if idx == 0 else "low",
                "rationale": f"Signs on {name}: {why}." + (f" It calls {', '.join(waits)}, which also shows trouble." if waits else "") + (" It has the strongest combined signs." if idx == 0 else " Weaker signs than the first answer."),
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


TOO_LARGE = "A number in the telemetry is too large."


def endless(items: list[Item]) -> bool:
    """A number with hundreds of digits is read as infinite. No comparison with it means anything, and it cannot be sent as JSON."""
    return any(math.isinf(i.get("value") or 0) for i in items)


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
    if endless(items):
        return {"ok": False, "error": TOO_LARGE}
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


def check_target(action: str, found: tuple[list[dict], list[dict]] | None, index: int | None) -> str | None:
    """A person can only confirm a cause that the newest investigation named, and only acknowledge a fault that it observed."""
    hypotheses, observed = found or ([], [])
    if action == "confirm":
        if not hypotheses:
            return "The newest investigation named no root cause, so there is nothing to confirm. You can acknowledge what was observed, or enter the cause yourself." if found else "Run an investigation first: there is no diagnosis to confirm."
        if index is not None and not 0 <= index < len(hypotheses):
            return "The newest investigation has no such diagnosis. Please load the page again."
    if action == "acknowledge":
        if not observed:
            return "The newest investigation observed no fault, so there is nothing to acknowledge."
        if index is None or not 0 <= index < len(observed):
            return "The newest investigation has no such observation. Please load the page again."
    return None


# ---------- recovery check ----------
def _stats(items: list[Item], service: str) -> dict:
    mine = [i for i in items if i["service"] == service]
    lat = [i["value"] for i in mine if (i["kind"] == "span" or (i["kind"] == "metric" and "latency" in i["text"].lower())) and isinstance(i.get("value"), (int, float))]
    errs = sum(1 for i in mine if i["kind"] == "log" and re.search(r"ERROR|WARN|OOM", i["text"], re.I))
    return {"errorLogs": errs, "maxLatencyMs": max(lat) if lat else None}


def _latency_was_fine(before_ms: float | None, after_ms: float | None, usual_ms: float | None) -> bool:
    """Latency was no problem before the change and is none now, so there was nothing that had to drop."""
    if before_ms is None or after_ms is None:
        return False
    high = (lambda ms: slower(ms, usual_ms)) if usual_ms is not None else (lambda ms: ms >= 1000)
    return not high(before_ms) and not high(after_ms) and not slower(after_ms, before_ms)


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
    if b["errorLogs"] > 0 and a["errorLogs"] <= b["errorLogs"] / 2 and _latency_was_fine(b["maxLatencyMs"], a["maxLatencyMs"], usual_latency(before).get(service)):
        gone = "No error logs any more" if a["errorLogs"] == 0 else "Error logs at least halved"
        return {**base, "verdict": "recovered", "reason": f"{gone}, and latency was not a problem before the change and did not get worse."}
    return {**base, "verdict": "not-recovered", "reason": "Error logs or latency did not drop enough compared with the earlier window."}


# ---------- data quality (empty / partial telemetry) ----------
def assess_data(items: list[Item]) -> dict:
    kinds = {k: sum(1 for i in items if i["kind"] == k) for k in ("log", "metric", "span", "event")}
    missing = [k for k, n in kinds.items() if n == 0]
    return {"total": len(items), "kinds": kinds, "missing": missing, "services": len({i["service"] for i in items})}
