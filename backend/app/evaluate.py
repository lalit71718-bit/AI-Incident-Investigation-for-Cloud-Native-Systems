"""Standalone evaluation: AEGIS vs the named raw-log baseline on incidents with known root causes, same telemetry for both.

  python -m app.evaluate [--fixtures] [--json out.json] [--md out.md]

Scored scenarios are harness-collected incidents (data/incidents, imported into PostgreSQL) that carry ground truth. Synthetic fixtures are
only included with --fixtures and the report says so: they are a smoke test, not evidence. Every scenario is reported, misses and failures included."""
from __future__ import annotations

import argparse
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from psycopg.types.json import Jsonb

from . import config, db, repo
from .baseline import baseline_raw
from .core import offline_hypotheses, redact_items
from .gemini import call_gemini
from .investigate import investigate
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


def run_eval(conn, *, include_fixtures: bool = False, gemini=call_gemini, investigate_fn=investigate, baseline_fn=baseline_raw) -> dict:
    key, model = config.gemini_key(), config.gemini_model()
    price_in, price_out = _price("GEMINI_PRICE_IN_PER_M"), _price("GEMINI_PRICE_OUT_PER_M")
    scs = scenarios(conn, include_fixtures)
    a_runs, b_runs, r_runs, rows, hyp_lists = [], [], [], [], []
    all_model = bool(key)
    for sc in scs:
        inc, truth, fid = sc["inc"], sc["truth"], sc["faultId"]
        a = investigate_fn(inc)
        if not a["mode"].startswith("gemini"):
            all_model = False  # any fallback or no-data taints the run, so it is labelled honestly
        pred = list(dict.fromkeys(h["service"] for h in a["hypotheses"]))[:3]
        rank = rank_of(pred, truth)
        a_runs.append({"rank": rank, "ms": a["latencyMs"], "tokensIn": a.get("tokensIn"), "tokensOut": a.get("tokensOut"), "error": "no model result" if a.get("failed") or a["mode"] == "no-data" else None})
        hyp_lists.append(a["hypotheses"])
        # Second baseline: the free rule-based correlation analyzer (no model), on the same redacted telemetry.
        r_pred = list(dict.fromkeys(h["service"] for h in offline_hypotheses(redact_items(inc["telemetry"]))))[:3]
        r_rank = rank_of(r_pred, truth)
        r_runs.append({"rank": r_rank, "ms": 0})
        b_pred, b_rank, b_err = None, None, None
        if key:
            try:
                b = baseline_fn(inc, key, model)
                b_pred, b_rank = b["services"], rank_of(b["services"], truth)
                b_runs.append({"rank": b_rank, "ms": b["latencyMs"], "tokensIn": b.get("tokensIn"), "tokensOut": b.get("tokensOut")})
            except Exception as e:  # noqa: BLE001  failure counts as a miss, never silently dropped
                b_err = str(e)
                b_runs.append({"rank": None, "ms": 0, "error": b_err})
        cv = citation_validity([a["hypotheses"]])
        rows.append({"incidentId": inc["id"], "faultId": fid, "truth": truth, "aegis": pred, "aegisMode": a["mode"], "aegisRank": rank, "baseline": b_pred, "baselineRank": b_rank, "baselineError": b_err, "rules": r_pred, "rulesRank": r_rank, "citationRate": cv["rate"], "retries": a.get("retries", 0), "dataQuality": a.get("dataQuality")})
    a_sum = summarize(a_runs)
    b_sum = summarize(b_runs) if key else None
    ran = {r["faultId"] for r in rows}
    not_run = [{"faultId": f["id"], "type": f["type"], "rootCauseService": f["rootCauseService"]} for f in load_catalog() if f["id"] not in ran]
    notes = []
    if not key:
        notes.append("No GEMINI_API_KEY: only the offline rule-based analyzer ran; there is no model baseline to compare against.")
    elif not all_model:
        notes.append("At least one AEGIS run did not produce a model result (fallback or no data); the AEGIS label is offline.")
    if price_in is None or price_out is None:
        notes.append("Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.")
    if include_fixtures:
        notes.append("Scope includes synthetic fixtures (smoke test). These are not evidence of real-world accuracy.")
    if not any(sc["inc"]["source"] == "collected" for sc in scs):
        notes.append("No harness-collected incident with ground truth exists yet; run the fault harness (harness/README.md).")
    if not_run:
        notes.append(f"{len(not_run)} of {len(load_catalog())} catalogued faults have no collected run and were NOT evaluated.")
    return {
        "at": datetime.now(timezone.utc).isoformat(),
        "scored": len(scs),
        "model": model if key else None,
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


def save_eval(conn, results: dict) -> str:
    rid = str(uuid.uuid4())
    conn.execute("INSERT INTO eval_runs (id, model, scored, results) VALUES (%s,%s,%s,%s)", (rid, results["model"], results["scored"], Jsonb(results)))
    return rid


# Runs stored before this moment were made while the test setup had broken product-catalog, so they are withdrawn.
WITHDRAWN_BEFORE = "2026-12-12T00:00:00+05:30"


def latest_eval(conn) -> dict | None:
    r = conn.execute("SELECT results FROM eval_runs WHERE at >= %s ORDER BY at DESC LIMIT 1", (WITHDRAWN_BEFORE,)).fetchone()
    return r["results"] if r else None


def to_markdown(r: dict) -> str:
    pct = lambda v: "n/a" if v is None else f"{v * 100:.0f}%"  # noqa: E731
    a, b, ru = r["aegis"], r["baseline"], r.get("rules")
    L = [f"# AEGIS evaluation ({r['at']})", "", f"Scope: {r['scope']}. Scenarios scored: {r['scored']}. Model: {r['model'] or 'none (offline rules)'}.", "",
         "| Metric | Rule-based (no model) | Raw-log Gemini baseline | AEGIS |", "|---|---|---|---|",
         f"| Top-1 | {pct(ru['summary']['top1']) if ru else 'n/a'} | {pct(b['summary']['top1']) if b else 'not run'} | {pct(a['summary']['top1'])} |",
         f"| Top-3 | {pct(ru['summary']['top3']) if ru else 'n/a'} | {pct(b['summary']['top3']) if b else 'not run'} | {pct(a['summary']['top3'])} |",
         f"| Citation validity (refs that exist and match) | not applicable | not applicable (no citations) | {pct(a['citation']['rate'])} ({a['citation']['verified']}/{a['citation']['refs']}) |",
         f"| Hypotheses fully verified | not applicable | not applicable | {a['citation']['fullyVerified']}/{a['citation']['hypotheses']} |",
         f"| Model failures / retries | n/a | {b['summary']['failed'] if b else 'n/a'} | {a['modelFailures']} / {a['retries']} |", "",
         "| Fault | Truth | AEGIS (mode) | Raw-log baseline | Rule-based |", "|---|---|---|---|---|"]
    for x in r["rows"]:
        L.append(f"| {x['faultId']} | {x['truth']} | {'rank ' + str(x['aegisRank']) if x['aegisRank'] else 'MISS'} ({x['aegisMode']}) | {('rank ' + str(x['baselineRank']) if x['baselineRank'] else 'MISS') if x['baseline'] is not None else ('ERROR' if x['baselineError'] else 'not run')} | {('rank ' + str(x['rulesRank']) if x.get('rulesRank') else 'MISS') if x.get('rules') is not None else 'n/a'} |")
    if r["notRun"]:
        L += ["", "Not evaluated (no collected run):", ", ".join(n["faultId"] for n in r["notRun"])]
    L += [""] + [f"- {n}" for n in r["notes"]]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fixtures", action="store_true", help="include synthetic fixtures as a smoke test")
    ap.add_argument("--json"), ap.add_argument("--md")
    args = ap.parse_args()
    db.migrate()
    with db.connect() as conn:
        repo.seed_fixtures(conn)
        data = Path(os.environ.get("AEGIS_DATA_DIR") or Path(__file__).resolve().parent.parent.parent / "data")
        repo.import_collected(conn, data / "incidents")
        res = run_eval(conn, include_fixtures=args.fixtures)
        save_eval(conn, res)
        conn.commit()
    md = to_markdown(res)
    if args.json:
        Path(args.json).write_text(json.dumps(res, indent=2), encoding="utf8")
    if args.md:
        Path(args.md).write_text(md, encoding="utf8")
    print(md)


if __name__ == "__main__":
    main()
