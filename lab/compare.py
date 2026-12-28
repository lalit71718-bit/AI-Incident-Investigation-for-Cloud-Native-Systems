"""The newest incident of the demo company: the truth beside AEGIS, its AI agent and two simple guesses, and how long every step took. Needs httpx.

    python lab/compare.py [incident id]

The truth comes from the Git repository of the shop, not from AEGIS. The two guesses use the same saved evidence as AEGIS: one takes the service with
the most error lines, the other the service with the largest share of failed requests. One incident proves nothing in general: lab/benchmark has the
comparison over 111 faults."""
from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime

import pipeline
from remediation_demo import Person, settings

FAILURE = {"errors": "answers with errors", "slow": "is slow", "not reachable": "is not reachable", "cpu": "needs too much CPU", "memory": "runs out of memory", "other": "other failure"}


def guesses(content: dict) -> dict[str, str]:
    """What somebody would say at a glance. A tie is said, because then the guess is only luck."""
    lines = Counter()
    for p in content["logPatterns"]:
        if p["window"] == "incident":
            lines[p["service"]] += p["count"]
    share = {s["of"]: s["failed"] / s["total"] for s in content["steps"] if s["window"] == "incident" and s["seenBy"] == "own" and s["total"] >= 5}

    def top(values: dict, close: float, unit) -> str:
        if not values or max(values.values()) <= 0:
            return "names nothing"
        best = max(values.values())
        names = sorted((s for s, v in values.items() if v >= best * (1 - close)), key=lambda s: (-values[s], s))
        return ", ".join(f"{s} ({unit(values[s])})" for s in names) + (": cannot decide" if len(names) > 1 else "")

    return {"lines": top(lines, 0.02, lambda v: f"{v} lines"), "share": top(share, 0.02, lambda v: f"{100 * v:.0f}% failed")}


def truth() -> dict | None:
    """The newest change that was made to break the shop."""
    try:
        commit, at = pipeline.git("log", "-1", "--fixed-strings", "--author=Ravi Developer", "--grep=Print the bank name on the receipt", "--format=%H %cI", "origin/main", cwd=pipeline._fetched()).split()
    except (ValueError, pipeline.Stopped, OSError):
        return None
    return {"commit": commit, "at": at}


def clock(iso: str | None) -> str:
    return datetime.fromisoformat(iso).astimezone().strftime("%H:%M:%S") if iso else "-"


def main() -> None:
    s = settings()
    boss = Person(s["DEMO_OWNER"], s["DEMO_PASSWORD"])
    wanted = sys.argv[1] if len(sys.argv) > 1 else None
    inc = next((i for i in boss.call("/api/investigate")["incidents"] if i.get("scope") and (not wanted or i["id"] == wanted)), None)
    if not inc:
        sys.exit("There is no incident with stored telemetry yet.")
    base = f"/api/incidents/{inc['id']}"
    runs = boss.call(f"{base}/runs")["runs"]
    if not runs:
        sys.exit(f"Incident {inc['id']} was not investigated yet. Open it in the Workbench and press Run Investigation.")
    view = boss.call(f"{base}/remediation")
    q = next((r for r in view["requests"] if r["execution"]), None)
    rid = q["investigationId"] if q else runs[0]["id"]
    run = boss.call(f"{base}/runs/{rid}")
    content = run["snapshot"]["content"]
    causes = [c for p in content["result"]["analysis"]["problems"] for c in p["causes"]]
    rec = q["recommendation"] if q else next(iter(view["recommendations"]), None)
    release = (rec or {}).get("release")
    last = boss.call(f"{base}/agent")["last"]
    said = last["report"] if last else None
    guess, real = guesses(content), truth()
    say = lambda c: f"{c['service']} {FAILURE.get(c['failure'], c['failure'])}, confidence {c['confidence']}"  # noqa: E731

    print(f"\nIncident {inc['id']}: {inc['title']}\n")
    rows = [("The truth (from Git)", f"payment-service answers with errors, because of commit {real['commit'][:7]}" if real else "not known: the shop has no bad release"),
            ("AEGIS, fixed rules", "; ".join(map(say, causes)) or "names no cause"),
            ("  and the change", f"commit {release['commit'][:7]} \"{release['title']}\", live {'right' if release['secondsBefore'] < 5 else str(release['secondsBefore']) + ' seconds'} before the first failure" if release and release["commit"] else "no release fits"),
            ("AI agent (Gemini)", ("; ".join(f"{c['service']}: {c['kind']}, confidence {c['confidence']}" for c in said["causes"]) or "names no cause") + f" ({last['model']})" if said else "no report for this incident"),
            ("Guess 1: most error lines", guess["lines"]), ("Guess 2: most failed requests", guess["share"])]
    for name, text in rows:
        print(f"  {name:<30} {text}")
    print("\n  The guesses name a service at most. They know no kind of failure, no change, and nothing that somebody could safely do.")

    x = q and q["execution"]
    check = q["verifications"][-1] if q and q["verifications"] else None
    first = (release or {}).get("firstFailure")
    steps = [("New version live", (release or {}).get("at")), ("First failure in the telemetry", first), ("Alert began", inc["scope"]["start"]), ("Cause named", run["run"]["at"]), ("Approved by a person", q and q["decidedAt"]),
             ("Change taken back and live", x and x["endedAt"]), (f"Recovery checked: {check['verdict']}" if check else "Recovery checked", check and check["at"])]
    print()
    for name, at in steps:
        after = f"{(datetime.fromisoformat(at) - datetime.fromisoformat(first)).total_seconds() / 60:+6.1f} min" if at and first else ""
        print(f"  {name:<44} {clock(at):>8}  {after}")
    if check:
        print(f"\n  {check['content']['reason']}")


if __name__ == "__main__":
    main()
