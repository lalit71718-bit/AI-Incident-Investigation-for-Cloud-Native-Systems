"""Scorer for the known faults: the 10 original runs in data/incidents and the 13 runs of Step 1, which are kept outside this repository.

  python -m app.known_benchmark --bench DIR --out result.json [--gemini] [--accept-served-model NAME] [--answer-report FILE]

DIR holds known/runs, known/proof, known.sha256, validity.json and validity.sha256. Every file must match its checksum before anything is scored.
With --gemini the rules of model_identity.py apply: preflight first, and the run stops without scores when another or an unknown model answers.
There is no default model to fall back to: GEMINI_MODEL has to name the approved one. A failed request counts as a miss, not as the offline answer.
The engine receives observations only (isolation.py). Correct answers go only to --answer-report. Held-out runs are refused.
Only runs that validity.json marks "valid" enter the accuracy figures."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import config
from .baseline import baseline_raw
from .core import offline_hypotheses, redact_items
from .evaluate import stopped_report
from .gemini import call_gemini
from .investigate import investigate
from .isolation import engine_input, write_answer_report
from .model_identity import IdentityGuard, ModelIdentityError, answer_failure, require_preflight, require_verified, summarize_identity
from .scoring import citation_validity, rank_of

REPO = Path(__file__).resolve().parent.parent.parent
PUBLIC = ("set", "id", "validity", "group", "mode", "rank", "rankLenient", "failure", "confidence", "check7", "evidenceRefs", "evidenceValid", "latencyMs", "waitedMs",
          "servicesInData", "rulesRank", "rawRan", "rawRank", "rawError", "rawLatencyMs", "geminiCalls")


class EvidenceError(Exception):
    """The evidence is not the recorded one, so nothing is scored."""


def check_files(listing: Path, folder: Path) -> set[str]:
    names = set()
    for line in listing.read_text(encoding="utf8").splitlines():
        if not line.strip() or line.startswith("#") or re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:]+Z", line):
            continue  # a comment, or the time at which the list was sealed
        m = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        if not m:
            raise EvidenceError(f"{listing.name} has a line that is not a checksum; nothing was scored.")
        digest, name = m.groups()
        f = folder / name
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            raise EvidenceError(f"{name} is missing or differs from {listing.name}; nothing was scored.")
        names.add(name)
    return names


def load_cases(bench: Path, repo: Path = REPO) -> list[dict]:
    listed = {"original": check_files(repo / "docs/benchmarks/original-runs.sha256", repo), "new": check_files(bench / "known.sha256", bench / "known")}
    if "validity.json" not in check_files(bench / "validity.sha256", bench):
        raise EvidenceError("validity.json is not in its checksum list; nothing was scored.")
    validity = json.loads((bench / "validity.json").read_text(encoding="utf8"))
    out = []
    for name, folder, prefix in (("original", repo / "data/incidents", "data/incidents/"), ("new", bench / "known/runs", "runs/")):
        for p in sorted(folder.glob("*.json")):
            if name == "original" and p.name.startswith("submitted-"):
                continue  # typed in by a user, never scored
            inc = json.loads(p.read_text(encoding="utf8"))
            fault = (inc.get("groundTruth") or {}).get("faultId", "")
            if fault.upper().startswith("H"):
                raise EvidenceError("A held-out run was found. This scorer is for known faults only; nothing was scored.")
            if prefix + p.name not in listed[name]:
                raise EvidenceError(f"{p.name} is not in the checksum list; nothing was scored.")
            case = p.stem if name == "new" else fault
            proof = json.loads((bench / f"known/proof/{case}.json").read_text(encoding="utf8")) if name == "new" else None
            out.append({"set": name, "case": case, "inc": inc, "truth": inc["groundTruth"]["rootCauseService"], "validity": validity[name][case], "proof": proof})
    return out


def affected(proof: dict) -> list[str]:
    """Services that independent Prometheus proof shows changed: errors appeared or handling time at least doubled (+20 ms)."""
    c, d, out = proof["control"], proof["during"], set()
    out |= {s for s, v in d["errors_per_min"].items() if v > c["errors_per_min"].get(s, 0) * 2 + 0.3}
    out |= {op.split(" | ")[0] for op, v in d["op_mean_ms"].items() if c["op_mean_ms"].get(op) is not None and v > 2 * c["op_mean_ms"][op] + 20}
    return sorted(out)


def score_case(n: int, c: dict, *, ask=None, guard: IdentityGuard | None = None) -> dict:
    """One row, with the correct answer. guard: a model run; without it only the offline rules answer."""
    truth, val, inc = c["truth"], c["validity"], engine_input(c["inc"], f"case-{n:02d}")
    r = investigate(inc, gemini=ask or call_gemini, allow_gemini=guard is not None, on_call=guard)
    failure = answer_failure(r, guard.expected) if guard else None
    pred = list(dict.fromkeys(h["service"] for h in r["hypotheses"]))[:3]
    rank = None if failure else rank_of(pred, truth)
    lenient = [] if failure else [x for x in (rank_of(pred, t) for t in [truth, *val.get("alsoAcceptable", [])]) if x]
    flagged = sorted(x["service"] for x in r["serviceMap"]["nodes"] if x["status"] == "trouble")
    aff = affected(c["proof"]) if c["proof"] else None
    cv = citation_validity([r["hypotheses"]])
    rules = list(dict.fromkeys(h["service"] for h in offline_hypotheses(redact_items(inc["telemetry"]))))[:3]
    row = {"set": c["set"], "id": inc["id"], "case": c["case"], "truth": truth, "validity": val["status"], "group": val["group"], "why": val["why"], "alsoAcceptable": val.get("alsoAcceptable", []),
           "mode": r["mode"], "failure": failure, "note": r.get("note"), "answers": pred, "rank": rank, "rankLenient": min(lenient, default=None),
           "confidence": [h["confidence"] for h in r["hypotheses"]], "check7": [h["check"]["verdict"] for h in r["hypotheses"]], "evidenceRefs": cv["refs"], "evidenceValid": cv["verified"],
           "latencyMs": r["latencyMs"], "waitedMs": r.get("waitedMs", 0), "reconsidered": r.get("reconsidered"), "servicesInData": len(r["serviceMap"]["nodes"]), "flagged": flagged,
           "truthFlagged": truth in flagged, "affectedByProof": aff, "flaggedNotAffected": sorted(set(flagged) - set(aff) - {truth}) if aff is not None else None,
           "mapSource": r["serviceMap"]["source"], "deepest": r["serviceMap"]["deepest"], "itemsOnTruth": sum(i["service"] == truth for i in inc["telemetry"]),
           "kinds": dict(Counter(i["kind"] for i in inc["telemetry"])), "hypotheses": r["hypotheses"], "rulesRank": rank_of(rules, truth),
           "geminiCalls": list(r["context"].get("geminiCalls") or []), "rawRan": False}
    if guard:
        try:
            b = baseline_raw(inc, config.gemini_key(), config.gemini_model(), gemini=ask or call_gemini, on_call=guard)
            require_verified(b["geminiCalls"], guard.expected)
            row.update(raw=b["services"], rawRan=True, rawRank=rank_of(b["services"], truth), rawLatencyMs=b["latencyMs"])
            row["geminiCalls"] += b["geminiCalls"]
        except ModelIdentityError:
            raise
        except Exception as e:  # noqa: BLE001  counts as a miss, never silently dropped
            row["rawError"] = str(e)
            row["geminiCalls"] += getattr(e, "calls", [])
    return row


def totals(rs: list[dict], model: bool) -> dict:
    n = len(rs)
    mean = lambda xs: round(statistics.mean(xs), 1) if xs else None  # noqa: E731
    return {"n": n, "top1": sum(r["rank"] == 1 for r in rs), "top3": sum(bool(r["rank"]) for r in rs), "top1Lenient": sum(r["rankLenient"] == 1 for r in rs), "top3Lenient": sum(bool(r["rankLenient"]) for r in rs),
            "noDiagnosis": sum(not r["answers"] for r in rs), "lowConfidenceFirst": sum(r["confidence"][:1] == ["low"] for r in rs), "modelFailures": sum(bool(r["failure"]) for r in rs),
            "evidenceValid": sum(r["evidenceValid"] for r in rs), "evidenceRefs": sum(r["evidenceRefs"] for r in rs), "latencyMedianMs": statistics.median([r["latencyMs"] for r in rs]) if n else None,
            "latencyMaxMs": max([r["latencyMs"] for r in rs], default=None), "flaggedMean": mean([len(r["flagged"]) for r in rs]), "servicesMean": mean([r["servicesInData"] for r in rs]),
            "truthFlagged": sum(r["truthFlagged"] for r in rs), "flaggedNotAffectedMean": mean([len(r["flaggedNotAffected"]) for r in rs if r["flaggedNotAffected"] is not None]),
            "rawTop1": sum(r.get("rawRank") == 1 for r in rs) if model else None, "rawTop3": sum(bool(r.get("rawRank")) for r in rs) if model else None}


def run(bench: Path, *, gemini: bool = False, accept_served_model: str | None = None, client=None, repo: Path = REPO, answers: list | None = None) -> dict:
    """The result holds no correct answers; `answers` collects the full rows separately. Raises ModelIdentityError or EvidenceError instead of scoring."""
    cases = load_cases(bench, repo)
    guard = checked = None
    ask = (lambda p, k, m: call_gemini(p, k, m, client=client)) if client else call_gemini
    if gemini:
        checked = require_preflight(config.gemini_key(), config.gemini_model(), accept=accept_served_model, client=client)
        guard = IdentityGuard(checked["expectedServedModel"])
    try:
        rows = [score_case(n, c, ask=ask, guard=guard) for n, c in enumerate(cases, 1)]
    except ModelIdentityError as e:
        e.preflight = checked
        raise
    if answers is not None:
        answers.extend(rows)
    pick = lambda name, *groups: [r for r in rows if r["set"] == name and r["validity"] == "valid" and (not groups or r["group"] in groups)]  # noqa: E731
    return {
        "at": datetime.now(timezone.utc).isoformat(), "gemini": gemini, "model": config.gemini_model() if gemini else None,
        "modelIdentity": {**summarize_identity(guard.records), "expected": guard.expected, "override": accept_served_model, "preflight": checked} if guard else None,
        "summary": {name: {"allRuns": sum(r["set"] == name for r in rows), "valid": totals(pick(name, "core"), gemini), "validPlusExtra": totals(pick(name), gemini)} for name in ("original", "new")},
        "rows": [{k: r[k] for k in PUBLIC if k in r} for r in rows],
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bench", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--gemini", action="store_true", help="real Gemini requests, at least two for every case")
    ap.add_argument("--accept-served-model", metavar="NAME", help="allow exactly this served model instead of the approved one")
    ap.add_argument("--answer-report", metavar="FILE", help="write the full rows with the correct answers to FILE, outside the repository")
    a = ap.parse_args(argv)
    if a.out.exists():
        sys.exit(f"{a.out} exists already; earlier results are never overwritten.")
    if a.answer_report:
        write_answer_report(a.answer_report, [])  # refuse a wrong place before anything runs
    answers: list[dict] = []
    try:
        res = run(a.bench, gemini=a.gemini, accept_served_model=a.accept_served_model, answers=answers)
    except EvidenceError as e:
        sys.exit(f"STOPPED: {e}")
    except ModelIdentityError as e:
        a.out.write_text(json.dumps(stopped_report(e), indent=1), encoding="utf8")
        print(f"INCOMPLETE: {e}")
        sys.exit(2)
    if a.answer_report:
        write_answer_report(a.answer_report, answers)
    a.out.write_text(json.dumps(res, indent=1), encoding="utf8")
    print(json.dumps(res["summary"], indent=1))


if __name__ == "__main__":
    main()
