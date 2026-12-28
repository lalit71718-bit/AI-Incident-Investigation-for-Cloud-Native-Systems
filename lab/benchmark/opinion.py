"""Asks Gemini for its second opinion about faults whose cause is known, and compares it on the same data with the fixed rules and two simple baselines.

    python lab/benchmark/opinion.py --api http://localhost:8000 --out gemini-1.jsonl --fresh 20
    python lab/benchmark/opinion.py --api http://localhost:8000 --out rules-1.jsonl --fresh 100 --without-gemini     only the rules and the baselines, no key needed

AEGIS must run on your own computer, with GEMINI_API_KEY in its .env and more room for telemetry (README.md). This program never sees the key.
One question is one request to Gemini, sometimes repeated after an HTTP 429. Everything is synthetic, and the generator was written by Claude,
so the numbers say nothing about real systems. Nothing is left out: a question without an answer is counted as one."""
import argparse
import json
import random
import secrets
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from aegis import Company  # noqa: E402
from render import render  # noqa: E402
from seal import variant  # noqa: E402
from unseen import send  # noqa: E402

METHODS = {"rules": "Fixed rules of AEGIS", "gemini": "Gemini, second opinion", "errorLines": "Baseline: the service with the most error lines", "worst": "Baseline: the service with the most failures or the largest slowdown"}
STOP_AFTER = 3  # questions in a row without an answer: the limit of the key is probably reached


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


def one(api: str, n: int, s: dict, gemini: bool = True) -> dict:
    c = Company(api, n, "benchmark")
    start = (datetime.now(timezone.utc) - timedelta(seconds=s["incident_s"] + 600)).replace(microsecond=0)
    end, ns = start + timedelta(seconds=s["incident_s"]), int(start.timestamp()) * 10**9
    bodies = render(s, ns, "benchmark")
    for signal, all_ in bodies.items():
        for b in all_:
            send(c, signal, b)
    iid = c.call("/api/incidents", {"title": "Problem in the shop", "alerts": "Please check this time.", "telemetryScope": {"start": start.isoformat(), "end": end.isoformat(), "environment": "benchmark", "source": "synthetic"}})["incident"]["id"]
    run = c.call("/api/investigate", {"incidentId": iid})
    o = c.call(f"/api/incidents/{iid}/runs/{run['investigationId']}/opinion", {})["opinion"] if gemini else {"opinion": None}
    said = o["opinion"] or {"causes": [], "doubts": [], "evidence": [], "invented": [], "figures": []}
    named = {"rules": [[x["service"], x["failure"]] for p in run["analysis"]["problems"] for x in p["causes"][:1]], **simple(bodies, ns, ns + s["incident_s"] * 10**9),
             "gemini": [[x["service"], x["failure"]] for x in said["causes"]] if o["opinion"] else None}  # also a cause without real evidence: it was said
    want = [[x["service"], x["failure"]] for x in s["expected"]["causes"]]
    out = {"run": s["id"], "basedOn": s["based_on"], "want": want, "named": named, "right": {k: judge(v, want) for k, v in named.items() if v is not None}}
    if not gemini:
        return out | {"state": "not asked"}
    parts = [*said["causes"], *said["doubts"], said]
    return out | {"agreement": (o["agreement"] or {}).get("result"), "state": o["state"], "error": o["error"],
            "answer": said.get("answer"), "cited": sum(len(p["evidence"]) for p in parts), "invented": sum(len(p["invented"]) for p in parts), "wrongNumbers": sum(len(p["figures"]) for p in parts), "marked": any(x["status"] == "unsupported" for x in said["causes"]), "seconds": o["latencyMs"] / 1000,
            "tokensIn": o["tokensIn"], "tokensOut": o["tokensOut"], "tokensThinking": o["tokensThinking"], "requests": o["requests"], "asked": o["model"], "served": o["servedModel"], "prompt": o["promptVersion"], "sent": o["sent"]}


def table(rows: list[dict], price_in: float | None = None, price_out: float | None = None) -> str:
    """All methods on the same faults: only those where Gemini answered, so that nobody has easier ones. The questions without an answer are counted below."""
    done = [r for r in rows if r.get("state") in ("answered", "not asked")]
    cause, none = [r for r in done if r["want"]], [r for r in done if not r["want"]]
    n = lambda rs, k, what: f"{sum(r['right'][k][what] for r in rs)} of {len(rs)}"
    out = [f"| Method | Right service, of {len(cause)} faults | Also the right kind of failure | Named a wrong service | Cause named although there is none, of {len(none)} |", "|---|---|---|---|---|"]
    out += [f"| {label} | {n(cause, k, 'service')} | {n(cause, k, 'kind') if k in ('rules', 'gemini') else 'names none'} | {n(cause, k, 'wrongService')} | {sum(not r['right'][k]['service'] for r in none)} of {len(none)} |" for k, label in METHODS.items() if all(k in r["right"] for r in done)]
    if done and done[0]["state"] == "not asked":
        return "\n".join([*out, "", f"- Faults and quiet times: {len(rows)}. Not done: {len(rows) - len(done)}. Gemini was not asked."])
    same = [r for r in done if r["agreement"] == "same"]
    cited, invented = sum(r["cited"] for r in done), sum(r["invented"] for r in done)
    spent = [r for r in rows if r.get("tokensIn") is not None]
    out += ["", f"- Questions: {len(rows)}. Answered in the agreed form: {len(done)}. Other answers: {sum(r.get('state') == 'unusable' for r in rows)}. No answer: {sum(r.get('state') == 'failed' for r in rows)}. Not done: {sum('notDone' in r for r in rows)}.",
            f"- Gemini and the rules gave the same answer {len(same)} times; it was right {sum(r['right']['rules']['kind'] for r in same)} times. They differed {len(done) - len(same)} times; then the rules were right {sum(r['right']['rules']['kind'] for r in done if r not in same)} times and Gemini {sum(r['right']['gemini']['kind'] for r in done if r not in same)} times.",
            f"- Cited items that exist: {cited} of {cited + invented}. Numbers that are not in the evidence: {sum(r['wrongNumbers'] for r in done)}. Answers with a cause that AEGIS marked as without real evidence: {sum(r['marked'] for r in done)}.",
            f"- Model that answered: {', '.join(sorted({str(r['served']) for r in done})) or 'none'}. Prompt: {', '.join(sorted({r['prompt'] for r in done})) or 'none'}."]
    if spent:
        a, b, t = (sum(r[k] or 0 for r in spent) for k in ("tokensIn", "tokensOut", "tokensThinking"))
        cost = (a * price_in + (b + t) * price_out) / 1e6 if price_in is not None and price_out is not None else None  # Google bills thinking like output
        out.append(f"- Per question: median {statistics.median(r['seconds'] for r in spent):.1f} s, {a // len(spent):,} tokens in, {b // len(spent):,} tokens out, {t // len(spent):,} for thinking." + (f" Cost by the prices given: {cost:.4f} USD for all, {cost / len(spent):.6f} USD for one." if cost is not None else ""))
    return "\n".join(out)


def main() -> None:
    p = argparse.ArgumentParser(description="Accuracy of the second opinion of Gemini, beside the fixed rules and two simple baselines.")
    p.add_argument("--api", required=True)
    p.add_argument("--out", required=True, type=Path, help="a new file; an earlier result is never replaced")
    p.add_argument("--fresh", type=int, default=0, help="also this many new random faults")
    p.add_argument("--seed", type=int, help="repeats the random faults of an earlier run")
    p.add_argument("--pause", type=float, default=5, help="seconds between two questions, because free keys have a limit per minute")
    p.add_argument("--without-gemini", action="store_true", help="only the fixed rules and the baselines; needs no key")
    p.add_argument("--price-in", type=float, help="USD for a million tokens in")
    p.add_argument("--price-out", type=float, help="USD for a million tokens out")
    a = p.parse_args()
    seed = a.seed if a.seed is not None else secrets.randbits(48)
    cases = json.loads((HERE / "scenarios.json").read_text(encoding="utf-8"))["scenarios"]
    rnd = random.Random(seed)
    cases += [variant(rnd, 1 + i % 10) | {"id": f"new-{i + 1}"} for i in range(a.fresh)]
    rows, silent = [], 0
    with a.out.open("x", encoding="utf-8") as f:
        f.write(json.dumps({"set": f"{len(cases) - a.fresh} known scenarios and {a.fresh} new random ones, all synthetic, generator by Claude", "seed": seed, "started": datetime.now(timezone.utc).isoformat(timespec="seconds"), "count": len(cases)}) + "\n")
        for n, s in enumerate(cases):
            try:
                r = one(a.api, n, s, not a.without_gemini)
            except Exception as e:  # written down as well, never silently left out
                r = {"run": s["id"], "basedOn": s.get("based_on"), "notDone": f"{type(e).__name__}: {e}"[:400]}
            rows.append(r)
            f.write(json.dumps(r) + "\n")
            f.flush()
            say = lambda v: "none" if not v else ", ".join(x + (f" ({k})" if k else "") for x, k in v)
            print(f"{n + 1}/{len(cases)} {r['run']}: " + (r.get("notDone") or f"true: {say(r['want'])} | rules: {say(r['named']['rules'])} | " + (f"Gemini: {say(r['named']['gemini']) if r['state'] == 'answered' else r['error']}" if not a.without_gemini else f"baselines: {say(r['named']['errorLines'])}; {say(r['named']['worst'])}")), flush=True)
            silent = silent + 1 if r.get("state") in (None, "failed") else 0
            if silent == STOP_AFTER:
                break
            if n + 1 < len(cases) and not a.without_gemini:
                time.sleep(a.pause)
    whole = len(rows) == len(cases)
    print(f"\n{'' if whole else f'INCOMPLETE: stopped after {len(rows)} of {len(cases)}, because {STOP_AFTER} questions in a row got no answer. Do not publish these numbers as a result.' + chr(10)}Seed {seed}\n\n{table(rows, a.price_in, a.price_out)}")
    sys.exit(0 if whole else 1)


if __name__ == "__main__":
    main()
