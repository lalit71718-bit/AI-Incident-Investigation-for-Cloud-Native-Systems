"""The final report of one remediation. Everything in it is read from stored records; nothing is judged again and nothing is written by a model.

Six kinds of statements are kept apart, because they do not weigh the same: what was measured, what AEGIS concluded, what it recommended, what people
decided, what was executed, and what the telemetry showed afterwards. A missing step is said, never left out."""
from __future__ import annotations

from datetime import datetime, timezone

from .. import repo
from ..intelligence import snapshots
from ..intelligence.errors import RunError
from . import verify
from .workflow import one

VERSION = "3.0-report-3"
NOT_CHECKED = "not checked"
CLAIM = "A larger share of requests fails than before: "  # in checks of version 2, also when the difference was one request at the edge of a window
LEFT = {  # the first remaining risk, after each result
    verify.PARTLY: "Trouble remains. Keep watching, and investigate again.",
    verify.NOT: "The trouble is not over. Investigate again.",
    verify.UNKNOWN: "It is not known whether the trouble is over. Keep watching, and check again when there is more telemetry.",
}


def _limits(check: dict | None) -> list[str]:
    """The limits stored with the check. Checks of version 1 stored the sentences of a recovery with every result, so those are replaced by the ones of their result."""
    if not check or not check["checksumOk"]:
        return []
    return [*verify.MEANS[check["verdict"]], *(x for x in check["content"]["limits"] if not any(x in m for m in verify.MEANS.values()))]


def _final(q: dict) -> tuple[str, str]:
    run, check = q["execution"], q["verifications"][-1] if q["verifications"] else None
    if check and check["checksumOk"]:
        return check["verdict"], check["content"]["reason"].replace(CLAIM, "Failed requests: ")  # the stored check stays as it is
    if check:
        return NOT_CHECKED, "The checksum of the recovery check is wrong, so its result is not used."
    if not run:
        return "nothing executed", {"pending": "The action waits for a decision.", "approved": "The action was approved, but not executed.", "rejected": "A person rejected the action.", "cancelled": "The request was cancelled."}[q["state"]]
    if run["state"] == "running":
        return NOT_CHECKED, "The execution is still running."
    if not run["canBeChecked"]:
        return "nothing executed", f"The execution failed: {run['error']}"
    return NOT_CHECKED, "The action was executed, but nobody has checked the recovery with telemetry yet. This is not a recovery."


def build(conn, org_id: str, org_name: str, incident: dict, request_id: str) -> dict:
    q = one(conn, org_id, incident["id"], request_id)
    shot = snapshots.load(conn, org_id, incident["id"], q["investigationId"])
    if not shot or not shot["checksumOk"]:
        raise RunError(409, "no_evidence", "The saved evidence of the investigation is damaged, so there is no report.")
    content, audit = shot["content"], repo.audit_for(conn, org_id, incident["id"])
    result, rec, run, check = content["result"], q["recommendation"], q["execution"], q["verifications"][-1] if q["verifications"] else None
    a = result["analysis"]
    begin = max((i for i, e in enumerate(audit) if e["action"] == "investigation_run" and e["at"] <= q["requestedAt"]), default=0)
    diagnosis = next((e for e in reversed(audit[begin:]) if e["action"] == "confirm" and e["at"] <= q["requestedAt"]), None)
    mine = {q["id"], *([run["id"]] if run else [])}
    trail = [e for i, e in enumerate(audit) if i == begin or diagnosis and e["id"] == diagnosis["id"] or e["action"].startswith("remediation_") and (any(x in e["detail"] for x in mine) or e["action"] == "remediation_refused" and e["at"] >= q["requestedAt"])]
    status, why = _final(q)
    risks = list(rec["sideEffects"][2:]) if status == "recovered" else list(rec["sideEffects"])
    left = [*([LEFT.get(status, "The trouble is not proven to be over. Keep watching, and investigate again.")] if status != "recovered" else [("The faulty change is out, but not repaired. It has to be repaired before it goes live again." if rec["action"]["id"] == "rollback-release" else "The reason behind the failure is not repaired by a restart. It can come back.")] if rec["action"]["id"] == "restart-service" else []), *risks, *rec["limits"]]
    limits = [*_limits(check), f"The data is {rec['source']}. " + ("It comes from an isolated test shop, not from a real system." if rec["source"] == "synthetic" else ""), "The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof."]
    if q["selfApproved"]:
        limits.append("The same person requested and approved the action.")
    return {
        "version": VERSION, "createdAt": datetime.now(timezone.utc).isoformat(), "company": org_name, "requestId": q["id"], "finalStatus": {"status": status, "reason": why, "request": q["stateLabel"]},
        "incident": {"id": incident["id"], "title": incident["title"], "alerts": incident["alerts"], **repo.scope_json(incident["scope"])},
        "observedFacts": {"kind": "measured in the telemetry", "investigationId": q["investigationId"], "evidenceSha256": shot["sha256"], "engine": shot["engine"], "observed": [{"service": o["service"], "signal": o["signal"], "text": o["text"], "evidence": o["evidence"]} for o in a["observed"]]},
        "investigation": {"kind": "conclusion of fixed rules", "answer": a["answer"], "reason": a["reason"], "cause": rec["cause"], "affected": rec["affected"], "evidence": rec["evidence"]},
        "recommendation": {"kind": "recommendation of fixed rules", "action": rec["action"]["name"], "actionId": rec["action"]["id"], "target": rec["target"], "why": rec["why"], "strength": rec["strength"], "strengthReason": rec["strengthReason"], "expected": rec["expected"], "sha256": q["recommendationSha256"]},
        "risk": rec["risk"] | {"sideEffects": rec["sideEffects"], "rollback": rec["action"]["rollback"]},
        "decisions": {"kind": "decided by people", "diagnosis": {"text": diagnosis["detail"], "by": diagnosis["actor"], "at": diagnosis["at"]} if diagnosis else None, "requestedBy": q["requestedBy"], "requestedAt": q["requestedAt"],
                      "decision": None if not q["decidedAt"] else "rejected" if q["state"] == "rejected" else "approved", "decidedBy": q["decidedBy"], "decidedAt": q["decidedAt"], "reason": q["decisionReason"], "cancelledBy": q["cancelledBy"], "cancelReason": q["cancelReason"]},
        "dryRun": {**q["dryRuns"][-1], "kind": "simulation, nothing was changed", "count": len(q["dryRuns"])} if q["dryRuns"] else None,
        "execution": {**run, "kind": "still running" if run["state"] == "running" else "really executed in the isolated test shop" if run["canBeChecked"] else "attempted, nothing was changed"} if run else None,
        "verification": {"kind": "conclusion from telemetry after the execution", "id": check["id"], "verdict": check["verdict"], "at": check["at"], "checkedBy": check["checkedBy"], "sha256": check["sha256"], **{k: check["content"][k] for k in ("reason", "windows", "signals", "measured", "newTrouble", "silent", "evidence", "rules")}, "reason": why, "checks": len(q["verifications"])} if check and check["checksumOk"] else None,
        "remainingRisks": left, "limitations": limits, "audit": trail,
    }


def _md(v) -> str:
    """Text of telemetry and of people, made harmless inside a table or a list."""
    return " ".join(str("–" if v is None else v).split()).replace("\\", "\\\\").replace("|", "\\|").replace("<", "&lt;").replace("`", "'")


def _at(iso: str | None) -> str:
    return f"{iso[:10]} {iso[11:19]} UTC" if iso else "–"


def markdown(r: dict) -> str:
    d, out = r["decisions"], []
    def head(title: str, kind: str | None = None) -> None:
        out.extend(["", f"## {title}", "", *([f"*{kind[0].upper()}{kind[1:]}.*", ""] if kind else [])])
    def points(rows) -> None:
        out.extend(f"- {_md(x)}" for x in rows)
    i, inv, rec, run, dry, check = r["incident"], r["investigation"], r["recommendation"], r["execution"], r["dryRun"], r["verification"]
    out += [f"# Remediation report: {_md(i['title'])}", "", "| | |", "|---|---|", f"| **Final status** | **{r['finalStatus']['status'].capitalize()}**. {_md(r['finalStatus']['reason'])} |", f"| Request | {r['finalStatus']['request']}, `{r['requestId']}` |",
            f"| Company, environment | {_md(r['company'])}, {_md(i['environment'])} ({i['source']} data) |", f"| Incident | `{i['id']}`, {_at(i['start'])} to {_at(i['end']) if i['end'] else 'still going on when reported'} |", f"| Report | {_at(r['createdAt'])}, from stored records only |"]
    head("1. Observed facts", r["observedFacts"]["kind"])
    points(f"{o['service']}: {o['text']} [{', '.join(o['evidence'][:6])}]" for o in r["observedFacts"]["observed"])
    out += ["", f"Investigation `{r['observedFacts']['investigationId']}`, saved evidence SHA-256 `{r['observedFacts']['evidenceSha256']}`. The labels in brackets name items of it."]
    head("2. Conclusion of the investigation", inv["kind"])
    out += [f"**{_md(inv['cause']['title'])}.** Confidence: {inv['cause']['confidence']} ({_md('; '.join(inv['cause']['confidenceReasons']))}).", ""]
    points(f"{x['service']} ({x['label']} impact): {x['text']}" for x in inv["affected"])
    head("3. Recommendation and risk", rec["kind"])
    out += [f"**{rec['action']}: {_md(rec['target'])}.** {_md(rec['why'])}", "", f"Evidence strength: {_md(rec['strengthReason'])}.", "", f"Risk: **{r['risk']['level']}**. {_md('; '.join(r['risk']['factors']))}.", ""]
    points(r["risk"]["sideEffects"])
    out += ["", f"Way back: {_md(r['risk']['rollback'])}"]
    head("4. Decisions of people", d["kind"])
    if d["diagnosis"]:
        out.append(f"- {_md(d['diagnosis']['text'])}: {_md(d['diagnosis']['by'])}, {_at(d['diagnosis']['at'])}")
    out.append(f"- Requested by {_md(d['requestedBy'])}, {_at(d['requestedAt'])}")
    out.append(f"- {d['decision'].capitalize()} by {_md(d['decidedBy'])}, {_at(d['decidedAt'])}. Reason: {_md(d['reason'])}" if d["decision"] else "- Not decided")
    if d["cancelledBy"]:
        out.append(f"- Cancelled by {_md(d['cancelledBy'])}. Reason: {_md(d['cancelReason'])}")
    head("5. Dry run", dry["kind"] if dry else None)
    if dry:
        out += [f"{'All conditions were met' if dry['state'] == 'passed' else 'Not possible at that time'}: {_md(dry['operator'])}, {_at(dry['startedAt'])}. {_md(dry['result']['would'])}", ""]
        points(f"{'OK' if c['ok'] else 'NOT MET'}: {c['text']}. {c['detail']}" for c in dry["result"]["conditions"])
    else:
        out.append("There was no dry run.")
    head("6. Execution", run["kind"] if run else None)
    if run:
        s = run["result"].get("answer") or {}
        out.append(f"Result: **{run['state']}**. Operator {_md(run['operator'])}, {_at(run['startedAt'])} to {_at(run['endedAt'])}, run `{run['id']}`." + (f" Start time of the service before: {_md(s['startedBefore'])}, after: {_md(s['startedAfter'])}." if s.get("startedAfter") and s.get("startedBefore") else "") + (f" {_md(run['error'])}" if run["error"] else ""))
        out += ["", "A successful execution is not a recovery."]
    else:
        out.append("Nothing was executed.")
    head("7. Recovery check", check["kind"] if check else None)
    if check:
        w = check["windows"]
        out += [f"**{check['verdict'].capitalize()}.** {_md(check['reason'])}", "", f"Before: {_at(w['before']['start'])} to {w['before']['end'][11:19]}. After: {_at(w['after']['start'])} to {w['after']['end'][11:19]}. Checked by {_md(check['checkedBy'])}, {_at(check['at'])}, SHA-256 `{check['sha256']}`.", "",
                "| Service | Window | Requests | Failed | Slowest 5% from | Error lines |", "|---|---|---|---|---|---|"]
        for m in check["measured"]:
            for name in ("usual", "before", "after"):
                x = m[name]
                out.append(f"| {_md(m['service'])} | {'normal times' if name == 'usual' else name} | {x['requests']} | {x['failed']}{'' if x['failedShare'] is None else f' ({_pct(x)})'} | {'–' if x['p95Ms'] is None else f'{_ms(x)} ms'} | {x['errorLines']} |")
        out += ["", "| Service | Signal | Before | After | Result |", "|---|---|---|---|---|"]
        out += [f"| {_md(s['service'])} | {s['label']} | {_md(s['before'])} | {_md(s['after'])} | {s['state']} |" for s in check["signals"]]
        if check["evidence"]:
            out += ["", "Examples of the stored records behind this:", ""]
            points(f"record {e['record']} ({e['window']}, {_at(e['at'])}) {e['service']}: {e['text']}{'' if not e['status'] else ', status ' + e['status']}" for name in ("before", "after") for e in [e for e in check["evidence"] if e["window"] == name][:6])
    else:
        out.append(_md(r["finalStatus"]["reason"]))
    head("8. Remaining risks")
    points(r["remainingRisks"])
    head("9. Limits of this report")
    points(r["limitations"])
    head("10. Audit log")
    points(f"{_at(e['at'])} [{e['action']}] {e['detail']} by {e['actor']} (entry {e['id']})" for e in r["audit"])
    return "\n".join(out) + "\n"


def _pct(x: dict) -> str:
    return f"{x['failedShare'] * 100:.1f}%"


def _ms(x: dict) -> str:
    return f"{x['p95Ms']:,.0f}"
