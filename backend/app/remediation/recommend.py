"""Which action fits a cause that an investigation named? Fixed rules over the saved evidence of that investigation; no model and no new reading.

The same snapshot always gives the same recommendations. A recommendation never sounds surer than the cause that it rests on. When no cause was named,
nothing is recommended, and the reason and the data that would help are said."""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from ..intelligence.snapshots import canonical
from .registry import ACTIONS, LEVELS, Action

VERSION = "3.0-recommend-2"
STRENGTH = ("weak", "moderate", "strong")

# Failure of the cause -> actions in order, how strong the reason can be at most, and the reason itself.
RULES: dict[str, tuple[tuple[str, str, str], ...]] = {
    "errors": (("restart-service", "moderate", "The failures start in this service itself. When something in its memory is broken, a restart clears it. The telemetry cannot show whether the reason lies in memory or in the program."),
               ("rollback-release", "weak", "Failures that start in the service itself can also come from a new version. AEGIS received no message that one went live shortly before.")),
    "slow": (("restart-service", "weak", "The extra time arises in this service itself. A restart helps when the service is stuck or worn out, not when it has too much work."),
             ("scale-service", "weak", "The extra time arises in this service itself. More capacity helps when it has too much work.")),
    "cpu": (("restart-service", "moderate", "The service uses far more CPU than before. A restart ends work that is stuck in a loop."),
            ("scale-service", "weak", "The service uses far more CPU than before. More capacity helps when the work is real.")),
    "memory": (("restart-service", "strong", "The memory of the service is nearly used up. A restart frees it at once, but does not repair a leak."),
               ("scale-service", "weak", "The memory of the service is nearly used up. A higher limit gives time to look for the reason.")),
    "not reachable": (("restart-service", "strong", "The service did not answer its callers or the health check. Starting it again is the direct remedy."),),
}
RELEASE_BEFORE = timedelta(minutes=30)  # a new version can cause a failure only some time later, but then other reasons become likelier
SAME_TIME = timedelta(seconds=60)       # the first failure of a counted signal is known to the minute
DATABASE = (("restore-database", "moderate", "The failures start at the calls to this database. AEGIS can prove these calls, but cannot look into the database."),)


def _why_none(analysis: dict) -> dict:
    missing = [*analysis["missing"], *(m for p in analysis["problems"] for m in p["missing"])]
    seen, out = set(), []
    for m in missing:
        if m["text"] not in seen:
            seen.add(m["text"])
            out.append({"text": m["text"], "wouldHelp": m["wouldHelp"], "evidence": m.get("evidence", [])})
    text = "No fault was found, so there is nothing to repair." if analysis["answer"] == "no fault found" else "The evidence is not sufficient for a recommendation: no root cause was named."
    return {"text": f"{text} {analysis['reason']}", "missing": out}


def _release(content: dict, service: str, observed: list[dict]) -> dict | None:
    """The release that may have brought the failure: the last one of this service before its first failure. Old snapshots have no releases."""
    mine = [r | {"at_": datetime.fromisoformat(r["at"])} for r in content.get("releases") or () if r["service"] == service]
    if not mine:
        return None
    began = min((datetime.fromisoformat(o["began"]) for o in observed if o["began"]), default=datetime.fromisoformat(content["scope"]["windows"]["incident"]["start"]))
    before = [r for r in mine if r["at_"] <= began + SAME_TIME]
    if not before or before[-1]["takesBack"] or began - before[-1]["at_"] > RELEASE_BEFORE:
        return None
    r = before[-1]
    s = round((began - r["at_"]).total_seconds())
    return {k: v for k, v in r.items() if k != "at_"} | {"firstFailure": began.isoformat(), "secondsBefore": max(0, s), "newer": len(mine) > mine.index(r) + 1}


def _by_release(rules: tuple, r: dict) -> tuple:
    """The same rules, when a new version went live shortly before: taking it back comes first, and a restart becomes weaker."""
    s = r["secondsBefore"]
    when = "right" if s < 5 else f"{s} seconds" if s < 120 else f"{s // 60} minutes"  # while a version is changed, the first requests already fail
    change = f" with the change \"{r['title']}\"" if r["title"] else ""
    back = ("rollback-release", "strong", f"Version {r['version'] or 'without a number'} of this service went live{change} {when} before its first failure. The version before it did not have this failure. That both happened together is a strong hint, not a proof.")
    return back, *((a, "weak", "A new version went live shortly before. When the reason is in the program, a restart only starts the same version again.") if a == "restart-service" else (a, cap, why) for a, cap, why in rules if a != "rollback-release")


def _why_not(action: Action, release: dict | None) -> str | None:
    """Taking a release back needs a release that is known exactly."""
    if action.id != "rollback-release":
        return action.why_not_executable if action.operation is None else None
    if not release:
        return action.why_not_executable
    if not release["commit"]:
        return "The message of the pipeline names no commit, so AEGIS does not know what to take back."
    return "After the failures began, another version of this service went live. A person has to look at it first." if release["newer"] else None


def _risk(action: Action, cause: dict, affected: list[dict], preliminary: bool) -> dict:
    """The risk of the action itself, raised one step for each thing that makes a mistake likelier or dearer."""
    level, factors = LEVELS.index(action.risk), [f"{action.name}: {action.risk} risk by itself"]
    if cause["confidence"] == "low":
        level += 1
        factors.append("Raised: the confidence in the cause is low, so this may be the wrong target")
    if preliminary:
        factors.append("The investigation was preliminary: data may have arrived later")
    if affected:
        factors.append(f"{len(affected)} other service(s) depend on the target in the affected requests: {', '.join(i['service'] for i in affected)}")
    return {"level": LEVELS[min(level, 2)], "factors": factors}


def build(content: dict) -> dict:
    """`content` is the saved snapshot of one investigation."""
    analysis, hypotheses = content["result"]["analysis"], content["result"]["hypotheses"]
    if not hypotheses:
        return {"version": VERSION, "recommendations": [], "insufficient": _why_none(analysis)}
    causes = {(p["problem"], c["service"]): (p, c) for p in analysis["problems"] for c in p["causes"]}
    out = []
    for index, h in enumerate(hypotheses):
        problem, cause = causes[h["problem"], h["service"]]
        candidate = next((x for x in problem["candidates"] if x["service"] == cause["service"]), None)
        observed = [o for o in analysis["observed"] if o["service"] == cause["service"]]
        affected = [i for i in cause["impact"] if i["label"] in ("direct", "indirect")]
        evidence = list(dict.fromkeys([*cause["evidence"], *(e for o in observed for e in o["evidence"]), *(e for s in (candidate or {}).get("supports", []) for e in s["evidence"])]))
        release = _release(content, cause["service"], observed)
        rules = DATABASE if cause["service"].startswith("db:") else RULES[cause["failure"]]
        for action_id, cap, why in _by_release(rules, release) if release else rules:
            action = ACTIONS[action_id]
            strength = STRENGTH[min(STRENGTH.index(cap), ("low", "medium", "high").index(cause["confidence"]))]
            reason = _why_not(action, release) or ""
            executable = not reason
            if executable and cause["confidence"] == "low":
                executable, reason = False, "The confidence in the cause is low. AEGIS executes nothing on a weak suspicion; the dry run is possible."
            if not action.fits(cause["service"]):
                executable, reason = False, "The name of the target is not a plain service name."
            limits = [x["text"] for x in (candidate or {}).get("opposes", [])] + [f"Could not be judged ({x['part']}): {x['why']}" for x in (candidate or {}).get("couldNotBeJudged", [])] + ([cause["open"]] if cause["open"] else [])
            item = {
                "version": VERSION, "hypothesisIndex": index, "action": action.public(), "target": cause["service"], "environment": content["scope"]["environment"], "source": content["scope"]["source"],
                "cause": {"title": cause["title"], "service": cause["service"], "failure": cause["failure"], "confidence": cause["confidence"], "confidenceReasons": cause["confidenceReasons"], "level": "hypothesis"},
                "why": why, "strength": strength,
                "strengthReason": f"{strength}: the confidence in the cause is {cause['confidence']}, and for this kind of failure the reason for the action is at most {cap}",
                "observed": [{"service": o["service"], "signal": o["signal"], "text": o["text"], "evidence": o["evidence"]} for o in observed],
                "affected": [{"service": i["service"], "label": i["label"], "text": f"{i['requests']} affected requests, seen along {' → '.join(i['path'])}", "requests": i["requests"], "evidence": i["evidence"]} for i in affected],
                "evidence": [release["id"], *evidence] if release and action.id == "rollback-release" else evidence, "expected": action.expected, "risk": _risk(action, cause, affected, content["scope"]["preliminary"]), "sideEffects": list(action.risks),
                "limits": limits, "executable": executable, "whyNotExecutable": reason,
            } | ({"release": release} if release and action.id == "rollback-release" else {})
            out.append(item | {"sha256": digest(item)})
    return {"version": VERSION, "recommendations": out, "insufficient": None}


def digest(item: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in item.items() if k != "sha256"}).encode()).hexdigest()
