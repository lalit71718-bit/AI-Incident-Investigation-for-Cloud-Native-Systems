"""Keeps the correct answers of evaluation incidents away from the diagnosis engine and from normal reports.

The engine receives an allowlist of observations, not "everything except the answer": incident ids name the fault (run-f01-...), and notes can describe it.
Only the evaluation (evaluate.py, known_benchmark.py) reads the correct answers. It writes them to a file only when --answer-report asks for one."""
from __future__ import annotations

import json
import os
from pathlib import Path

INCIDENT_FIELDS = ("window", "alerts", "telemetry", "dependencies")
ITEM_FIELDS = ("id", "kind", "service", "ts", "text", "value", "baseline")  # baseline: the value measured without a fault, an observation like the others
ROW_FIELDS = ("case", "aegisMode", "aegisRank", "aegisFailure", "baselineRan", "baselineRank", "baselineError", "rulesRank", "citationRate", "retries", "dataQuality", "geminiCalls")


def engine_input(incident: dict, case: str = "incident") -> dict:
    out = {"id": case, **{k: incident[k] for k in INCIDENT_FIELDS if k in incident}}
    if "telemetry" in out:
        out["telemetry"] = [{k: i[k] for k in ITEM_FIELDS if k in i} for i in out["telemetry"]]
    return out


def public_results(r: dict) -> dict:
    """Evaluation results without the correct answers. Answers of AEGIS are left out as well: "rank 1" next to an answer gives the correct one away.
    Also used when showing results stored before this rule; the stored record itself is not changed."""
    rows = []
    for n, x in enumerate(r.get("rows") or [], 1):
        x = {"case": f"case-{n:02d}", "baselineRan": x.get("baseline") is not None, **x}
        rows.append({k: x[k] for k in ROW_FIELDS if k in x})
    return {**r, "rows": rows, "notRun": [{"faultId": f["faultId"]} for f in r.get("notRun") or []]}


def write_answer_report(path: str, rows: list[dict]) -> None:
    """The restricted file for the evaluator: correct answers next to the given ones. Never inside a repository, readable only by its owner."""
    p = Path(path).resolve()
    if any((d / ".git").exists() for d in p.parents):
        raise SystemExit("--answer-report holds the correct answers, so it must be outside the repository.")
    with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf8") as f:
        json.dump({"restricted": "Contains the correct answers. Do not share, commit or import into AEGIS.", "rows": rows}, f, indent=1)
