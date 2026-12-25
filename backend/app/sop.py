"""Standard operating procedure (SOP): the same seven checks, in the same order, for every incident.

Checks 1-6 run in plain code BEFORE the model and their findings are given to it. Check 7 runs AFTER the model and tests each
answer against the service map: is this service a likely cause, or only a victim of a service it calls?
A check never deletes or reorders an answer. It labels it, and if the first answer fails, the model is asked once to reconsider."""
from __future__ import annotations

import re

from .depmap import blamed as blamed_by, names_other, norm, normal_value, own_signs, trouble, usual_latency

MAX_EVIDENCE = 5


def _step(sid: str, title: str, status: str, finding: str, evidence: list[str] | None = None) -> dict:
    return {"id": sid, "title": title, "status": status, "finding": finding, "evidence": (evidence or [])[:MAX_EVIDENCE]}


def _names(services) -> str:
    s = list(dict.fromkeys(services))
    return ", ".join(s[:6]) + (f" and {len(s) - 6} more" if len(s) > 6 else "")


def _about_others(bad: list[dict], items: list[dict]) -> str:
    """Says which bad log lines are complaints about a call to another service, so that the caller is not taken for the cause."""
    known = {norm(i["service"]): i["service"] for i in items}
    about: dict[tuple, int] = {}
    for i in bad:
        if to := names_other(i, known):
            about[i["service"], to] = about.get((i["service"], to), 0) + 1
    top = sorted(about.items(), key=lambda a: -a[1])[:3]
    return "".join(f" {n} of them on {at} {'is' if n == 1 else 'are'} about failed calls to {to}, which points to {to} rather than {at}." for (at, to), n in top)


def _signals(sid: str, title: str, kind: str, items: list[dict], what: str) -> dict:
    usual = usual_latency(items)
    mine = [i for i in items if i["kind"] == kind]
    if not mine:
        return _step(sid, title, "no-data", f"No {what} were collected.")
    bad = [i for i in mine if trouble(i, usual.get(i["service"]))]
    if not bad:
        return _step(sid, title, "clear", f"Nothing unusual in {len(mine)} {what}.")
    # one item per service first, so that a noisy service cannot hide the others
    first = {i["service"]: i for i in reversed(bad)}
    order = [i for i in bad if first[i["service"]] is i] + [i for i in bad if first[i["service"]] is not i]
    return _step(sid, title, "found", f"{len(bad)} of {len(mine)} {what} look wrong, on {_names(i['service'] for i in bad)}." + _about_others(bad, items), [i["id"] for i in order])


def run_checks(alerts: list[str], items: list[dict], service_map: dict) -> list[dict]:
    """Checks 1-6. `items` must already be redacted."""
    names = [n["service"] for n in service_map["nodes"]]
    text = " ".join(alerts)
    # whole names only: "frontend-web" must not count as "frontend"
    named = [n for n in names if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text, re.I)]
    steps = [_step("alerts", "Read the alerts", "found" if named else "clear", f"The alerts name {_names(named)}." if named else "The alerts do not name a known service.")]

    events = sorted((i for i in items if i["kind"] == "event"), key=lambda i: trouble(i) is None)  # crashes first
    steps.append(
        _step("changes", "Look for recent changes", "found", "; ".join(f"{e['service']}: {e['text'][:120]}" for e in events[:3]) + ".", [e["id"] for e in events])
        if events else _step("changes", "Look for recent changes", "no-data", "No change events were collected.")
    )

    deep = service_map["deepest"]
    if service_map["source"] == "measured":
        failing = [f"{e['from']} to {e['to']}" for e in service_map["edges"] if e["errors"]]
        steps.append(_step("calls", "Follow the service calls", "found" if deep or failing else "clear",
                           (f"Failed calls: {_names(failing)}. " if failing else "No failed calls. ") + (f"The trouble goes as deep as {_names(deep)}." if deep else "No single end point stands out.")))
    else:
        steps.append(_step("calls", "Follow the service calls", "no-data", "Service calls were not recorded for this incident, so causes and victims cannot be told apart this way."))

    steps.append(_signals("metrics", "Compare the metrics", "metric", items, "metrics"))
    steps.append(_signals("traces", "Check the requests", "span", items, "requests"))
    steps.append(_signals("logs", "Read the error logs", "log", items, "log lines"))
    return steps


def findings_text(steps: list[dict]) -> str:
    """What the model gets to see of checks 1-6."""
    return "\n".join(f"{n}. {s['title']}: {s['finding']}" + (f" [{', '.join(s['evidence'])}]" if s["evidence"] else "") for n, s in enumerate(steps, 1))


def judge(service: str, items: list[dict], service_map: dict) -> dict:
    """Check 7 for one answer: {"verdict": "fits" | "victim" | "no-signs" | "unclear", "reason"}."""
    node = next((n for n in service_map["nodes"] if norm(n["service"]) == norm(service)), None)
    if node is None:
        return {"verdict": "no-signs", "reason": f"{service or 'This service'} does not appear in the collected data."}
    name = node["service"]
    if node["status"] != "trouble":
        return {"verdict": "no-signs", "reason": f"{name} shows no sign of trouble in the collected data."}
    if service_map["source"] != "measured":
        return {"verdict": "unclear", "reason": f"{name} shows trouble, but service calls were not recorded, so it could be a victim of another service."}
    blamed = blamed_by(name, service_map)
    if not blamed:
        return {"verdict": "fits", "reason": f"{name} shows trouble and no service it calls does."}
    if own := own_signs(node):
        return {"verdict": "unclear", "reason": f"{name} calls {_names(blamed)}, which also shows trouble, but it has a sign of its own: {', '.join(own)}."}
    return {"verdict": "victim", "reason": f"{name} calls {_names(blamed)}, which also shows trouble. {name} may only be waiting for it."}


def apply_judgement(hypotheses: list[dict], items: list[dict], service_map: dict) -> None:
    for h in hypotheses:
        h["check"] = judge(h["service"], items, service_map)


def judgement_step(hypotheses: list[dict]) -> dict:
    if not hypotheses:
        return _step("verdict", "Cause or victim?", "no-data", "There was no answer to test.")
    words = {"fits": "fits as a cause", "victim": "is likely a victim", "no-signs": "shows no sign of trouble", "unclear": "is unclear"}
    parts = "; ".join(f"answer {n} ({h['service'] or 'no service'}) {words[h['check']['verdict']]}" for n, h in enumerate(hypotheses, 1))
    return _step("verdict", "Cause or victim?", "found" if hypotheses[0]["check"]["verdict"] == "fits" else "warning", parts[0].upper() + parts[1:] + ".")


def needs_second_look(hypotheses: list[dict]) -> bool:
    return bool(hypotheses) and hypotheses[0]["check"]["verdict"] in ("victim", "no-signs")


def outcome(hypotheses: list[dict], items: list[dict], service_map: dict) -> dict:
    """What the investigation as a whole can say: "diagnosis", "no-fault" or "insufficient". Plain rules, for answers from any source.
    "no-fault" speaks about the collected data only; it does not prove that the system is healthy."""
    troubled = [n["service"] for n in service_map["nodes"] if n["status"] == "trouble"]
    if troubled:
        if hypotheses:
            return {"outcome": "diagnosis", "outcomeReason": f"Signs of trouble on {_names(troubled)}."}
        return {"outcome": "insufficient", "outcomeReason": f"There are signs of trouble on {_names(troubled)}, but not enough evidence to name a cause."}
    kinds = {i["kind"] for i in items}
    if "metric" not in kinds or not kinds & {"span", "log"}:
        return {"outcome": "insufficient", "outcomeReason": "Too little was collected to tell whether something is wrong: metrics and either requests or log lines are needed."}
    normal = any(normal_value(i) is not None for i in items if i["kind"] == "metric")
    return {"outcome": "no-fault", "outcomeReason": "No sign of a fault in the collected data. This does not prove that the system is healthy." + ("" if normal else " No normal values were available, so only fixed limits were checked.")}
