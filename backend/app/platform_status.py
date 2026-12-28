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
              "rule": "Built and tested counts in full. Built but never used for real counts at most 50%. Planned counts 0%."}

LEVELS = {
    "verified": "Checked with real tests",
    "tested": "Checked by test programs only",
    "partial": "Works, with known gaps",
    "not-established": "Not checked yet",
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
    {"area": "The AI (Google Gemini)", "level": "verified", "evidence": "It was used for real on this server. Every failure and every second try is written down.", "doc": "docs/EVALUATION.md"},
    {"area": "Checking the proof", "level": "verified", "evidence": "When the AI names a line as proof, a program checks that this line exists and belongs to that service. The numbers are on this page.", "doc": "backend/app/core.py"},
    {"area": "A person decides, and all is written down", "level": "tested", "evidence": "The server allows nothing without an approval. It writes down who did what, and nobody can change that list later.", "doc": "backend/tests/test_api_db.py"},
    {"area": "Hiding secrets", "level": "partial", "evidence": "Login tokens, API keys and email addresses are hidden before the AI or a person sees the data. It can miss other secrets.", "doc": "backend/app/core.py"},
    {"area": "Protection against misuse", "level": "tested", "evidence": "Too many requests are stopped, and the AI has a daily limit. We have not tried it with very many users.", "doc": "docs/DEPLOYMENT.md"},
    {"area": "Login", "level": "partial", "evidence": "Passwords are stored safely. Missing: a new password by email, a check of the email address, and a second login step.", "doc": "backend/app/auth.py"},
    {"area": "Big apps", "level": "partial", "evidence": "Measured once with made-up data. Not tried on a big real app.", "doc": "docs/results/scaling-live.md"},
    {"area": "Checked by outside engineers", "level": "not-established", "evidence": "No engineer from outside our team has reviewed AEGIS yet.", "doc": "docs/PRACTITIONER_FEEDBACK.md"},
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
        level, label = "not-established", "Not known yet"
        detail = "No valid test yet. The first one was withdrawn because our own test setup had broken a service. We measure again."
    elif n < MIN_SCENARIOS:
        level, label = "not-established", "Not known yet"
        detail = (f"{n} of {CATALOGUED_FAULTS} planned real tests are done. We need at least {MIN_SCENARIOS} before we say how good AEGIS is. "
                  f"AEGIS had the right cause in its first 3 answers in {top3} of {n}.")
    elif t3 < 0.5:
        level, label, detail = "low", "Low", f"In {top3} of {n} real tests ({_pct(t3)}%) the right cause was in the first 3 answers. Our goal is {_pct(TARGET_TOP3)}%, so this is far below it."
    elif t3 < TARGET_TOP3:
        level, label, detail = "moderate", "Medium", f"In {top3} of {n} real tests ({_pct(t3)}%) the right cause was in the first 3 answers. Our goal is {_pct(TARGET_TOP3)}%, so this is below it."
    else:
        level, label, detail = "meets-target", "Goal reached (few tests)", f"In {top3} of {n} real tests ({_pct(t3)}%) the right cause was in the first 3 answers. Our goal of {_pct(TARGET_TOP3)}% is reached, but with few tests."
    fallback = [r["faultId"] for r in rows if str(r.get("aegisMode") or "").startswith("offline")]
    if fallback:
        detail += f" In {', '.join(fallback)} the AI did not answer, so fixed rules did."
    return {"level": level, "label": label, "detail": detail, "scored": n, "planned": CATALOGUED_FAULTS, "top1": top1, "top3": top3,
            "baselineTop3": b3, "minScenarios": MIN_SCENARIOS, "targetTop3Percent": _pct(TARGET_TOP3),
            "rule": f"We count how often the right cause is in the first 3 answers. Fewer than {MIN_SCENARIOS} real tests: not known yet. Below 50%: low. Below {_pct(TARGET_TOP3)}%: medium. From {_pct(TARGET_TOP3)}%: goal reached."}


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
    assessments.insert(0, {"area": "Finding the right cause", "level": acc["level"], "levelLabel": acc["label"], "evidence": acc["detail"], "doc": "docs/EVALUATION.md"})
    total = int(ver["total"])
    if acc["level"] == "not-established":
        headline = "Prototype: checking the proof and asking a person work. We do not know yet how often AEGIS finds the right cause."
    else:
        headline = f"Prototype: checking the proof and asking a person work. How often AEGIS finds the right cause: {acc['label'].lower()}, measured with few tests."
    return {
        "headline": headline,
        "accuracy": dict(acc, source=source, rows=[{k: r[k] for k in ("faultId", "truth", "aegis", "aegisRank")} for r in rows]),
        "verification": {"modelHypotheses": total, "fullyVerified": int(ver["verified"]), "unsupported": int(ver["unsupported"]),
                         "rate": None if not total else round(int(ver["verified"]) / total, 3),
                         "scope": "your company"},
        "runs": {"total": stats["runs"], "modelRuns": stats["model_runs"], "failedRuns": stats["failed_runs"], "retries": stats["retries"]},
        "assessments": assessments,
        "levels": LEVELS,
        "completion": COMPLETION,
    }
