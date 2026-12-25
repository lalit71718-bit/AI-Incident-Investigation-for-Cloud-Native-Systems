"""Standalone evaluation: AEGIS vs the named raw-log baseline on incidents with known root causes, same telemetry for both.

  python -m app.evaluate [--fixtures] [--json out.json] [--md out.md] [--preflight-only] [--accept-served-model NAME] [--answer-report FILE]

With a Gemini key a preflight check runs first, and the run stops as soon as another model than the approved one answers (model_identity.py).
A stopped run is reported as INCOMPLETE without accuracy figures and is not stored.

The correct answers stay in this module: the engine receives observations only, and no report, stored result or API answer shows them (isolation.py).
--answer-report writes them to a separate file outside the repository, for the person who runs the evaluation.

Scored scenarios are harness-collected incidents (data/incidents, imported into PostgreSQL) that carry ground truth. Synthetic fixtures are
only included with --fixtures and the report says so: they are a smoke test, not evidence. Every scenario is reported, misses and failures included."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from psycopg.types.json import Jsonb

from . import config, db, repo
from .baseline import baseline_raw
from .core import offline_hypotheses, redact_items
from .depmap import build_map
from .gemini import call_gemini
from .investigate import investigate
from .isolation import engine_input, public_results, write_answer_report
from .model_identity import APPROVED_MODEL, IdentityGuard, ModelIdentityError, answer_failure, preflight, require_preflight, require_verified, summarize_identity
from .scoring import citation_validity, cost_per_incident, rank_of, summarize

FAULTS = Path(__file__).resolve().parent.parent.parent / "harness" / "faults.json"
FIXTURE_TRUTH = {"inc-checkout-latency": ("fixture-checkout", "paymentservice"), "inc-cart-oom": ("fixture-cart", "cartservice")}


def _price(name: str) -> float | None:
    v = os.environ.get(name)
    try:
        return float(v) if v else None
    except ValueError:
        return None


def load_catalog() -> list[dict]:
    try:
        return json.loads(FAULTS.read_text(encoding="utf8"))["faults"]
    except (OSError, ValueError, KeyError):
        return []


def scenarios(conn, include_fixtures: bool) -> list[dict]:
    # Built-in samples only (org None): a company's incidents must never enter a shared evaluation.
    out = []
    for meta in repo.list_incidents(conn, None):
        inc = repo.get_incident(conn, None, meta["id"])
        if inc["source"] == "collected" and inc.get("groundTruth"):
            out.append({"inc": inc, "faultId": inc["groundTruth"]["faultId"], "truth": inc["groundTruth"]["rootCauseService"]})
        elif include_fixtures and inc["source"] == "fixture" and inc["id"] in FIXTURE_TRUTH:
            fid, truth = FIXTURE_TRUTH[inc["id"]]
            out.append({"inc": inc, "faultId": fid, "truth": truth})
    return out


def run_eval(conn, *, include_fixtures: bool = False, gemini=call_gemini, investigate_fn=investigate, baseline_fn=baseline_raw, expected_model: str = APPROVED_MODEL) -> dict:
    """The rows of this result hold the correct answers. Everything that leaves this module goes through public_results first."""
    key, model = config.gemini_key(), config.gemini_model()
    price_in, price_out = _price("GEMINI_PRICE_IN_PER_M"), _price("GEMINI_PRICE_OUT_PER_M")
    scs = scenarios(conn, include_fixtures)
    a_runs, b_runs, r_runs, rows, hyp_lists = [], [], [], [], []
    all_model = bool(key)
    for n, sc in enumerate(scs, 1):
        truth, fid = sc["truth"], sc["faultId"]
        case = f"case-{n:02d}"
        inc = engine_input(sc["inc"], case)  # the diagnosis engine never receives the answer, nor the id or note that hint at it
        a = investigate_fn(inc)
        if not a["mode"].startswith("gemini"):
            all_model = False  # any fallback or no-data taints the run, so it is labelled honestly
        failure = answer_failure(a, expected_model) if key else None
        pred = list(dict.fromkeys(h["service"] for h in a["hypotheses"]))[:3]
        rank = None if failure else rank_of(pred, truth)  # the offline rules answering for a failed model is a miss of the model
        a_runs.append({"rank": rank, "ms": a["latencyMs"], "tokensIn": a.get("tokensIn"), "tokensOut": a.get("tokensOut"), "tokensThinking": (a.get("tokenUsage") or {}).get("thinking"), "error": failure or ("no data" if a["mode"] == "no-data" else None)})
        hyp_lists.append(a["hypotheses"])
        # Second baseline: the free rule-based correlation analyzer (no model), on the same redacted telemetry.
        rule_items = redact_items(inc["telemetry"])
        r_pred = list(dict.fromkeys(h["service"] for h in offline_hypotheses(rule_items, build_map(rule_items, inc.get("dependencies")))))[:3]
        r_rank = rank_of(r_pred, truth)
        r_runs.append({"rank": r_rank, "ms": 0})
        b_pred, b_rank, b_err = None, None, None
        calls = list((a.get("context") or {}).get("geminiCalls") or [])
        if key:
            try:
                b = baseline_fn(inc, key, model)
                require_verified(b.get("geminiCalls"), expected_model)
                b_pred, b_rank = b["services"], rank_of(b["services"], truth)
                b_runs.append({"rank": b_rank, "ms": b["latencyMs"], "tokensIn": b.get("tokensIn"), "tokensOut": b.get("tokensOut"), "tokensThinking": (b.get("tokenUsage") or {}).get("thinking")})
                calls += b.get("geminiCalls") or []
            except ModelIdentityError:
                raise  # stops the whole run; an ordinary failure below only counts as a miss
            except Exception as e:  # noqa: BLE001  failure counts as a miss, never silently dropped
                b_err = str(e)
                calls += getattr(e, "calls", [])
                b_runs.append({"rank": None, "ms": 0, "error": b_err})
        cv = citation_validity([a["hypotheses"]])
        rows.append({"case": case, "incidentId": sc["inc"]["id"], "faultId": fid, "truth": truth, "aegis": pred, "aegisMode": a["mode"], "aegisRank": rank, "aegisFailure": failure, "baseline": b_pred, "baselineRan": b_pred is not None, "baselineRank": b_rank, "baselineError": b_err, "rules": r_pred, "rulesRank": r_rank, "citationRate": cv["rate"], "retries": a.get("retries", 0), "dataQuality": a.get("dataQuality"), "geminiCalls": calls})
    a_sum = summarize(a_runs)
    b_sum = summarize(b_runs) if key else None
    ran = {r["faultId"] for r in rows}
    not_run = [{"faultId": f["id"], "type": f["type"], "rootCauseService": f["rootCauseService"]} for f in load_catalog() if f["id"] not in ran]
    notes = []
    if not key:
        notes.append("No GEMINI_API_KEY: only the offline rule-based analyzer ran; there is no model baseline to compare against.")
    elif not all_model:
        notes.append("At least one AEGIS run did not produce a model result (fallback or no data); it counts as a miss and the AEGIS label is offline.")
    if price_in is None or price_out is None:
        notes.append("Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.")
    answered = [r for r in a_runs + b_runs if r.get("tokensIn") is not None]
    if price_in is not None and price_out is not None and any(r.get("tokensThinking") is None for r in answered):
        notes.append("Google did not report thinking tokens for every answer; the cost leaves out what was not reported.")
    if include_fixtures:
        notes.append("Scope includes synthetic fixtures (smoke test). These are not evidence of real-world accuracy.")
    if not any(sc["inc"]["source"] == "collected" for sc in scs):
        notes.append("No harness-collected incident with ground truth exists yet; run the fault harness (harness/README.md).")
    if not_run:
        notes.append(f"{len(not_run)} of {len(load_catalog())} catalogued faults have no collected run and were NOT evaluated.")
    return {
        "at": datetime.now(timezone.utc).isoformat(),
        "scored": len(scs),
        "model": model if key else None,  # the model that was REQUESTED; see modelIdentity for the one that answered
        "modelIdentity": summarize_identity([c for r in rows for c in r["geminiCalls"]]) if key else None,
        "scope": "fixtures+collected" if include_fixtures else "collected",
        "aegis": {
            "mode": "gemini" if all_model and scs else "offline-heuristic",
            "summary": a_sum,
            "costPerIncident": cost_per_incident(a_sum, price_in, price_out),
            "citation": citation_validity(hyp_lists),
            "retries": sum(r["retries"] for r in rows),
            "modelFailures": sum(1 for r in a_runs if r.get("error")),
        },
        "baseline": {"summary": b_sum, "costPerIncident": cost_per_incident(b_sum, price_in, price_out)} if b_sum else None,
        "rules": {"summary": summarize(r_runs)},
        "notes": notes,
        "rows": rows,
        "notRun": not_run,
    }


def run_benchmark(conn, *, include_fixtures: bool = False, accept_served_model: str | None = None, client=None, answers: list | None = None) -> dict:
    """run_eval with the model-identity rules. Raises ModelIdentityError when preflight fails or another model answers; nothing is scored then.
    Without a key only the offline rules run, so there is no model to check. The result holds no correct answers; `answers` collects them separately."""

    def public(res: dict) -> dict:
        if answers is not None:
            answers.extend({k: x[k] for k in ("case", "incidentId", "faultId", "truth", "aegis", "aegisRank", "baseline", "baselineRank", "rules", "rulesRank")} for x in res["rows"])
        return public_results(res)

    key = config.gemini_key()
    if not key or not scenarios(conn, include_fixtures):
        return public(run_eval(conn, include_fixtures=include_fixtures))
    checked = require_preflight(key, config.gemini_model(), accept=accept_served_model, client=client)
    guard = IdentityGuard(checked["expectedServedModel"])
    ask = (lambda p, k, m: call_gemini(p, k, m, client=client)) if client else call_gemini
    try:
        res = run_eval(conn, include_fixtures=include_fixtures, investigate_fn=lambda inc: investigate(inc, gemini=ask, on_call=guard),
                       baseline_fn=lambda inc, k, m: baseline_raw(inc, k, m, gemini=ask, on_call=guard), expected_model=guard.expected)
    except ModelIdentityError as e:
        e.preflight = checked
        raise
    res["modelIdentity"] = {**summarize_identity(guard.records), "expected": guard.expected, "override": accept_served_model, "preflight": checked}
    if accept_served_model:
        res["notes"].insert(0, f"MODEL OVERRIDE: the served model {accept_served_model} was accepted explicitly.")
    return public(res)


def stopped_report(e: ModelIdentityError) -> dict:
    """What is kept of a stopped run: why it stopped, never a score."""
    return {"at": datetime.now(timezone.utc).isoformat(), "status": "INCOMPLETE", "reason": str(e), "stoppedBy": e.record, "preflight": e.preflight}


def save_eval(conn, results: dict) -> str:
    results, rid = public_results(results), str(uuid.uuid4())
    conn.execute("INSERT INTO eval_runs (id, model, scored, results) VALUES (%s,%s,%s,%s)", (rid, results["model"], results["scored"], Jsonb(results)))
    return rid


# Runs stored before this moment were made while the test setup had broken product-catalog, so they are withdrawn.
WITHDRAWN_BEFORE = "2026-12-12T00:00:00+05:30"


def latest_eval(conn) -> dict | None:
    r = conn.execute("SELECT results FROM eval_runs WHERE at >= %s ORDER BY at DESC LIMIT 1", (WITHDRAWN_BEFORE,)).fetchone()
    return public_results(r["results"]) if r else None  # results stored earlier still hold the correct answers


def to_markdown(r: dict) -> str:
    r = public_results(r)
    pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"  # noqa: E731
    a, b, ru = r["aegis"], r["baseline"], r.get("rules")
    ident = r.get("modelIdentity") or {}
    title = f"# AEGIS evaluation ({r['at']})" + (" - MODEL OVERRIDE" if ident.get("override") else "")
    L = [title, "", f"Scope: {r['scope']}. Scenarios scored: {r['scored']}. Model: {r['model'] or 'none (offline rules)'}.", "",
         *([f"Requested model: {r['model']}. Served model reported by Google: {', '.join(ident.get('served') or []) or 'unavailable'}.", ""] if r["model"] else []),
         "| Metric | Rule-based (no model) | Raw-log Gemini baseline | AEGIS |", "|---|---|---|---|",
         f"| Top-1 | {pct(ru['summary']['top1']) if ru else 'n/a'} | {pct(b['summary']['top1']) if b else 'not run'} | {pct(a['summary']['top1'])} |",
         f"| Top-3 | {pct(ru['summary']['top3']) if ru else 'n/a'} | {pct(b['summary']['top3']) if b else 'not run'} | {pct(a['summary']['top3'])} |",
         f"| Citation validity (refs that exist and match) | not applicable | not applicable (no citations) | {pct(a['citation']['rate'])} ({a['citation']['verified']}/{a['citation']['refs']}) |",
         f"| Hypotheses fully verified | not applicable | not applicable | {a['citation']['fullyVerified']}/{a['citation']['hypotheses']} |",
         f"| Model failures / retries | n/a | {b['summary']['failed'] if b else 'n/a'} | {a['modelFailures']} / {a['retries']} |", "",
         "Correct answers are not shown here (see --answer-report).", "", "| Case | AEGIS (mode) | Raw-log baseline | Rule-based |", "|---|---|---|---|"]
    for x in r["rows"]:
        L.append(f"| {x['case']} | {'rank ' + str(x['aegisRank']) if x['aegisRank'] else 'MISS'} ({x['aegisMode']}) | {('rank ' + str(x['baselineRank']) if x['baselineRank'] else 'MISS') if x['baselineRan'] else ('ERROR' if x['baselineError'] else 'not run')} | {('rank ' + str(x['rulesRank']) if x.get('rulesRank') else 'MISS') if 'rulesRank' in x else 'n/a'} |")
    if r["notRun"]:
        L += ["", "Not evaluated (no collected run):", ", ".join(n["faultId"] for n in r["notRun"])]
    L += [""] + [f"- {n}" for n in r["notes"]]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixtures", action="store_true", help="include synthetic fixtures as a smoke test")
    ap.add_argument("--preflight-only", action="store_true", help="check the key, API and served model with one tiny request, then stop")
    ap.add_argument("--accept-served-model", metavar="NAME", help="allow exactly this served model instead of the approved one; shown in the report")
    ap.add_argument("--answer-report", metavar="FILE", help="also write the correct answers next to the given ones to FILE, outside the repository")
    ap.add_argument("--json"), ap.add_argument("--md")
    args = ap.parse_args()
    if args.preflight_only:
        p = preflight(config.gemini_key(), config.gemini_model(), accept=args.accept_served_model)
        print(json.dumps(p, indent=2))
        sys.exit(0 if p["ok"] else 2)
    if args.answer_report:
        write_answer_report(args.answer_report, [])  # refuse a wrong place before anything runs
    answers: list[dict] = []
    db.migrate()
    with db.connect() as conn:
        repo.seed_fixtures(conn)
        data = Path(os.environ.get("AEGIS_DATA_DIR") or Path(__file__).resolve().parent.parent.parent / "data")
        repo.import_collected(conn, data / "incidents")
        try:
            res = run_benchmark(conn, include_fixtures=args.fixtures, accept_served_model=args.accept_served_model, answers=answers)
        except ModelIdentityError as e:
            rep = stopped_report(e)
            if args.json:
                Path(args.json).write_text(json.dumps(rep, indent=2), encoding="utf8")
            if args.md:
                Path(args.md).write_text(f"# AEGIS evaluation ({rep['at']}) - INCOMPLETE\n\n{rep['reason']}\n\nNo accuracy figures: the run did not finish.\n", encoding="utf8")
            print(f"INCOMPLETE: {rep['reason']}")
            sys.exit(2)
        save_eval(conn, res)
        conn.commit()
    md = to_markdown(res)
    if args.answer_report:
        write_answer_report(args.answer_report, answers)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2), encoding="utf8")
    if args.md:
        Path(args.md).write_text(md, encoding="utf8")
    print(md)


if __name__ == "__main__":
    main()
