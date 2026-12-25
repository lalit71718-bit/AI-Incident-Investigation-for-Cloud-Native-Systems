"""What the platform can honestly say about its own reliability.

Nothing here is a made-up score. Each area has an evidence level, live numbers come from this deployment's database,
and diagnosis accuracy is derived by a stated rule from scored real faults. When the database holds no scored evaluation
the recorded results listed below are used; update RECORDED_EVALUATIONS (and docs/EVALUATION.md) whenever a new fault is run.
"""
from __future__ import annotations

from . import evaluate as ev
from . import repo

MIN_SCENARIOS = 5          # fewer scored real faults than this: no accuracy claim at all
TARGET_TOP3 = 0.75         # target stated in docs/EVALUATION.md (a target, not a result)
CATALOGUED_FAULTS = 12
COMPLETION = {"percent": 65, "asOf": "2026-12-13", "source": "docs/REQUIREMENTS_PROGRESS.md",
              "rule": "Strict count: only work that is built and verified counts in full; built but never run for real is capped at 50%; planned is 0%."}

LEVELS = {
    "verified": "Checked with real runs",
    "tested": "Automated tests only",
    "partial": "Works, with known gaps",
    "not-established": "No evidence yet",
}

# Recorded real-fault results, used when this database holds no evaluation (docs/results/eval-live-round2.json).
# The 11 December run is withdrawn and not listed: the test setup had broken product-catalog.
RECORDED_EVALUATIONS: list[dict] = [
    {'faultId': 'F01', 'truth': 'ad', 'aegis': ['product-catalog', 'shipping', 'flagd'], 'aegisRank': None, 'aegisMode': 'gemini', 'baseline': ['quote', 'shipping', 'checkout'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F02', 'truth': 'ad', 'aegis': ['ad', 'payment', 'otel-collector'], 'aegisRank': 1, 'aegisMode': 'gemini', 'baseline': ['ad', 'recommendation', 'checkout'], 'baselineRank': 1, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F04', 'truth': 'payment', 'aegis': ['product-catalog', 'flagd', 'frontend-proxy'], 'aegisRank': None, 'aegisMode': 'gemini', 'baseline': ['otel-collector', 'shipping', 'frontend-web'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F05', 'truth': 'product-catalog', 'aegis': ['cart', 'checkout', 'frontend-proxy'], 'aegisRank': None, 'aegisMode': 'gemini', 'baseline': ['otel-collector'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F06', 'truth': 'cart', 'aegis': ['shipping', 'checkout', 'frontend-proxy'], 'aegisRank': None, 'aegisMode': 'gemini', 'baseline': ['quote'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F07', 'truth': 'ad', 'aegis': ['shipping', 'cart', 'ad'], 'aegisRank': 3, 'aegisMode': 'gemini', 'baseline': ['shipping'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F08', 'truth': 'payment', 'aegis': ['shipping', 'cart', 'recommendation'], 'aegisRank': None, 'aegisMode': 'gemini', 'baseline': ['shipping', 'quote'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F09', 'truth': 'image-provider', 'aegis': ['shipping', 'checkout', 'frontend-proxy'], 'aegisRank': None, 'aegisMode': 'gemini', 'baseline': ['quote'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F11', 'truth': 'frontend', 'aegis': ['shipping', 'quote', 'checkout'], 'aegisRank': None, 'aegisMode': 'gemini', 'baseline': ['quote', 'shipping'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
    {'faultId': 'F12', 'truth': 'recommendation', 'aegis': ['frontend-proxy', 'shipping', 'recommendation'], 'aegisRank': 3, 'aegisMode': 'offline-heuristic', 'baseline': ['quote', 'shipping', 'checkout'], 'baselineRank': None, 'source': 'docs/results/eval-live-round2.md', 'recordedOn': '2026-12-13'},
]

ASSESSMENTS = [
    {"area": "Gemini integration", "level": "verified", "evidence": "Real Gemini runs through the deployed API; retries, failures and token counts are recorded per run.", "doc": "docs/EVALUATION.md"},
    {"area": "Citation checking", "level": "verified", "evidence": "Plain code checks that every cited telemetry id exists and matches the claim's service. Unit-tested; live totals are shown on this page.", "doc": "backend/app/core.py"},
    {"area": "Human approval and audit trail", "level": "tested", "evidence": "Approval is enforced on the server; the audit table is append-only (database trigger) and records who acted. Covered by automated tests.", "doc": "backend/tests/test_api_db.py"},
    {"area": "Redaction of secrets", "level": "partial", "evidence": "Three narrow patterns (bearer tokens, API keys, emails) run before the model and before the browser. Tested, not exhaustive.", "doc": "backend/app/core.py"},
    {"area": "Public-site protections", "level": "tested", "evidence": "Rate limits, a daily Gemini cap and a disabled evaluation run are covered by tests; they have not been load-tested.", "doc": "docs/DEPLOYMENT.md"},
    {"area": "Login", "level": "partial", "evidence": "Hashed passwords and server-side sessions. No password reset, email verification or multi-factor authentication.", "doc": "backend/app/auth.py"},
    {"area": "Behaviour on larger environments", "level": "partial", "evidence": "Cost versus input size measured once on synthetic noise; no run on a larger real system.", "doc": "docs/results/scaling-live.md"},
    {"area": "Practitioner validation", "level": "not-established", "evidence": "No on-call engineer has reviewed the platform yet.", "doc": "docs/PRACTITIONER_FEEDBACK.md"},
]


def _pct(x):
    return None if x is None else round(x * 100)


def _rows_from_eval(res: dict | None) -> tuple[list[dict], str]:
    if res and res.get("rows"):
        # Stored results hold ranks but no correct answers (isolation.public_results), so the page gets the case number and says that they are not shown.
        return [{"faultId": r["case"], "truth": "not shown", "aegis": ["not shown"], "aegisRank": r.get("aegisRank"),
                 "baselineRank": r.get("baselineRank"), "aegisMode": r.get("aegisMode")} for r in res["rows"]], "this deployment's database"
    return RECORDED_EVALUATIONS, "recorded results in the repository"


def accuracy_confidence(rows: list[dict]) -> dict:
    n = len(rows)
    top1 = sum(1 for r in rows if r["aegisRank"] == 1)
    top3 = sum(1 for r in rows if r["aegisRank"] and r["aegisRank"] <= 3)
    b3 = sum(1 for r in rows if r.get("baselineRank") and r["baselineRank"] <= 3)
    t3 = top3 / n if n else None
    if n == 0:
        level, label = "not-established", "Not established"
        detail = "No valid scored run yet. The first run was withdrawn because our test setup had broken one service; it is being measured again."
    elif n < MIN_SCENARIOS:
        level, label = "not-established", "Not established"
        detail = (f"{n} real fault(s) scored out of {CATALOGUED_FAULTS} planned. At least {MIN_SCENARIOS} are needed before any accuracy claim. "
                  f"On the {n} scored, AEGIS had the true cause in its top 3 in {top3} of {n}.")
    elif t3 < 0.5:
        level, label, detail = "low", "Low", f"Top-3 accuracy {_pct(t3)}% on {n} faults, well below the {_pct(TARGET_TOP3)}% target."
    elif t3 < TARGET_TOP3:
        level, label, detail = "moderate", "Moderate", f"Top-3 accuracy {_pct(t3)}% on {n} faults, below the {_pct(TARGET_TOP3)}% target."
    else:
        level, label, detail = "meets-target", "Meets target (small sample)", f"Top-3 accuracy {_pct(t3)}% on {n} faults, at or above the {_pct(TARGET_TOP3)}% target; still a small sample."
    fallback = [r["faultId"] for r in rows if str(r.get("aegisMode") or "").startswith("offline")]
    if fallback:
        detail += f" Includes {', '.join(fallback)}, answered by the offline rules because the Gemini call failed."
    return {"level": level, "label": label, "detail": detail, "scored": n, "planned": CATALOGUED_FAULTS, "top1": top1, "top3": top3,
            "baselineTop3": b3, "minScenarios": MIN_SCENARIOS, "targetTop3Percent": _pct(TARGET_TOP3),
            "rule": f"Fewer than {MIN_SCENARIOS} scored real faults: not established. Otherwise top-3 below 50%: low; below {_pct(TARGET_TOP3)}%: moderate; at or above: meets target."}


def build(conn, org_id: str) -> dict:
    stats = repo.run_stats(conn, org_id)
    ver = conn.execute(
        """SELECT count(*) AS total,
                  count(*) FILTER (WHERE h->>'status' = 'confirmed-by-verifier') AS verified,
                  count(*) FILTER (WHERE h->>'status' = 'unsupported') AS unsupported
           FROM investigations i, jsonb_array_elements(i.hypotheses) h
           WHERE i.org_id=%s AND i.mode LIKE 'gemini%%'""", (org_id,)
    ).fetchone()
    rows, source = _rows_from_eval(ev.latest_eval(conn))
    acc = accuracy_confidence(rows)
    assessments = [dict(a, levelLabel=LEVELS[a["level"]]) for a in ASSESSMENTS]
    assessments.insert(0, {"area": "Diagnosis accuracy", "level": acc["level"], "levelLabel": acc["label"], "evidence": acc["detail"], "doc": "docs/EVALUATION.md"})
    total = int(ver["total"])
    if acc["level"] == "not-established":
        headline = "Prototype: the checking and approval mechanisms work, but diagnosis accuracy is not yet established."
    else:
        headline = f"Prototype: the checking and approval mechanisms work, but diagnosis accuracy is {acc['label'].lower()} on a small sample ({acc['detail']})"
    return {
        "headline": headline,
        "accuracy": dict(acc, source=source, rows=[{k: r[k] for k in ("faultId", "truth", "aegis", "aegisRank")} for r in rows]),
        "verification": {"modelHypotheses": total, "fullyVerified": int(ver["verified"]), "unsupported": int(ver["unsupported"]),
                         "rate": None if not total else round(int(ver["verified"]) / total, 3),
                         "scope": "Gemini-backed hypotheses of your company"},
        "runs": {"total": stats["runs"], "modelRuns": stats["model_runs"], "failedRuns": stats["failed_runs"], "retries": stats["retries"]},
        "assessments": assessments,
        "levels": LEVELS,
        "completion": COMPLETION,
    }
