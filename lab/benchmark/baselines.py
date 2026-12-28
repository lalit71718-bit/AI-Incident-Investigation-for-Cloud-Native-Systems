"""Compares the fixed rules with two simple guesses, on the same synthetic faults whose cause is known. No key and no model is needed.

    python lab/benchmark/baselines.py --api http://localhost:8000 --out rules-1.jsonl --fresh 100

AEGIS must run on your own computer with more room for telemetry (README.md). Everything is synthetic, and the generator was written by Claude,
so the numbers say nothing about real systems. Nothing is left out: a fault that could not be done is counted as one.
The AI agent is measured by detect.py --agent."""
import argparse
import json
import random
import secrets
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from aegis import Company  # noqa: E402
from render import render  # noqa: E402
from seal import variant  # noqa: E402
from unseen import send  # noqa: E402

METHODS = {"rules": "Fixed rules of AEGIS", "errorLines": "Baseline: the service with the most error lines", "worst": "Baseline: the service with the most failures or the largest slowdown"}


def simple(bodies: dict, start_ns: int, end_ns: int) -> dict:
    """What somebody would guess at a glance. Both name one service or none; neither knows a kind of failure or who calls whom."""
    name = lambda r: next(a["value"]["stringValue"] for a in r["resource"]["attributes"] if a["key"] == "service.name")
    lines, seen = Counter(), defaultdict(lambda: {"n": 0, "failed": 0, "ms": 0.0, "before": 0, "msBefore": 0.0})
    for r in (r for b in bodies["logs"] for r in b["resourceLogs"]):
        lines[name(r)] += sum(x["severityNumber"] >= 17 and start_ns <= int(x["timeUnixNano"]) <= end_ns for s in r["scopeLogs"] for x in s["logRecords"])
    for r in (r for b in bodies["traces"] for r in b["resourceSpans"]):
        for x in (x for s in r["scopeSpans"] for x in s["spans"] if x["kind"] == 2):
            at, q = int(x["startTimeUnixNano"]), seen[name(r)]
            ms = (int(x["endTimeUnixNano"]) - at) / 1e6
            if at < start_ns:
                q["before"] += 1
                q["msBefore"] += ms
            elif at <= end_ns:
                q["n"] += 1
                q["ms"] += ms
                q["failed"] += (x.get("status") or {}).get("code") == 2
    slower = lambda q: min(1, q["ms"] / q["n"] / (q["msBefore"] / q["before"]) / 10) if q["msBefore"] else 0  # ten times slower counts like every request failing
    worst = {s: max(q["failed"] / q["n"], slower(q)) for s, q in seen.items() if q["n"] >= 5}
    top = max(worst, key=worst.get, default=None)
    return {"errorLines": [[lines.most_common(1)[0][0], None]] if lines and max(lines.values()) else [], "worst": [[top, None]] if top and worst[top] >= 0.15 else []}


def judge(named: list, want: list) -> dict:
    """`service`: exactly the right services. `kind`: also the right kind of failure. Without a cause in the data, both mean that nothing was named."""
    a, b = {s for s, _ in named}, {s for s, _ in want}
    return {"service": a == b, "kind": {tuple(x) for x in named} == {tuple(x) for x in want}, "wrongService": bool(a - b)}


def one(api: str, n: int, s: dict) -> dict:
    c = Company(api, n, "benchmark")
    start = (datetime.now(timezone.utc) - timedelta(seconds=s["incident_s"] + 600)).replace(microsecond=0)
    end, ns = start + timedelta(seconds=s["incident_s"]), int(start.timestamp()) * 10**9
    bodies = render(s, ns, "benchmark")
    for signal, all_ in bodies.items():
        for b in all_:
            send(c, signal, b)
    iid = c.call("/api/incidents", {"title": "Problem in the shop", "alerts": "Please check this time.", "telemetryScope": {"start": start.isoformat(), "end": end.isoformat(), "environment": "benchmark", "source": "synthetic"}})["incident"]["id"]
    run = c.call("/api/investigate", {"incidentId": iid})
    named = {"rules": [[x["service"], x["failure"]] for p in run["analysis"]["problems"] for x in p["causes"][:1]], **simple(bodies, ns, ns + s["incident_s"] * 10**9)}
    want = [[x["service"], x["failure"]] for x in s["expected"]["causes"]]
    return {"run": s["id"], "basedOn": s["based_on"], "want": want, "named": named, "right": {k: judge(v, want) for k, v in named.items()}}


def table(rows: list[dict]) -> str:
    done = [r for r in rows if "right" in r]
    cause, none = [r for r in done if r["want"]], [r for r in done if not r["want"]]
    n = lambda rs, k, what: f"{sum(r['right'][k][what] for r in rs)} of {len(rs)}"  # noqa: E731
    out = [f"| Method | Right service, of {len(cause)} faults | Also the right kind of failure | Named a wrong service | Cause named although there is none, of {len(none)} |", "|---|---|---|---|---|"]
    out += [f"| {label} | {n(cause, k, 'service')} | {n(cause, k, 'kind') if k == 'rules' else 'names none'} | {n(cause, k, 'wrongService')} | {sum(not r['right'][k]['service'] for r in none)} of {len(none)} |" for k, label in METHODS.items()]
    return "\n".join([*out, "", f"- Faults and quiet times: {len(rows)}. Not done: {len(rows) - len(done)}."])


def main() -> None:
    p = argparse.ArgumentParser(description="The fixed rules beside two simple guesses.")
    p.add_argument("--api", required=True)
    p.add_argument("--out", required=True, type=Path, help="a new file; an earlier result is never replaced")
    p.add_argument("--fresh", type=int, default=0, help="also this many new random faults")
    p.add_argument("--seed", type=int, help="repeats the random faults of an earlier run")
    a = p.parse_args()
    seed = a.seed if a.seed is not None else secrets.randbits(48)
    cases = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]
    rnd = random.Random(seed)
    cases += [variant(rnd, 1 + i % 10) | {"id": f"new-{i + 1}"} for i in range(a.fresh)]
    rows = []
    with a.out.open("x", encoding="utf-8") as f:
        f.write(json.dumps({"set": f"{len(cases) - a.fresh} known scenarios and {a.fresh} new random ones, all synthetic, generator by Claude", "seed": seed, "started": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(cases)}) + "\n")
        for n, s in enumerate(cases):
            try:
                r = one(a.api, n, s)
            except Exception as e:  # written down as well, never silently left out
                r = {"run": s["id"], "basedOn": s.get("based_on"), "notDone": f"{type(e).__name__}: {e}"[:400]}
            rows.append(r)
            f.write(json.dumps(r) + "\n")
            f.flush()
            say = lambda v: "none" if not v else ", ".join(x + (f" ({k})" if k else "") for x, k in v)
            print(f"{n + 1}/{len(cases)} {r['run']}: " + (r.get("notDone") or f"true: {say(r['want'])} | rules: {say(r['named']['rules'])}"), flush=True)
    print(f"\nSeed {seed}\n\n{table(rows)}")


if __name__ == "__main__":
    main()
