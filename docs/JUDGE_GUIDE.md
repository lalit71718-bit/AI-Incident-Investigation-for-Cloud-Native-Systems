# Judge guide: a 10-minute walk through AEGIS

> **WITHDRAWN (13 December 2026): do not quote the real-fault accuracy figures below.** The test setup had broken the `product-catalog` service in most runs, so they measure that setup, not AEGIS. **Current result (13 December): AEGIS top-3 3 of 10, top-1 1 of 10; see [eval-live-round2.md](results/eval-live-round2.md).**

Live site: https://aegis-incident-investigation.vercel.app. Source: this repository. The free API sleeps when idle, so open the site a few minutes early.

This guide is for the **live site** and its older way: pasted text with Gemini, shown with the built-in samples. The live site follows `main`. It has no test shop, so the investigation of stored telemetry and the repair are shown locally: see the [mentor demo](DEMO_SCRIPT.md#mentor-demo-in-10-minutes).

AEGIS is a decision-support prototype. The live site does not run actions and is not production-ready. Where something is unproven, the platform says so. This guide points at exactly that.

## Before you start

1. Open the site and click **Open platform**.
2. **Create account** with any email and a password of 10+ characters. Use a password you use nowhere else. (Or use the shared reviewer login, if the team gave you one.)
3. Create a company with an invented name. Every company has its own workspace.

## The walk-through

| # | Do this | You should see | Requirement it shows |
|---|---|---|---|
| 1 | Read the **Dashboard** | A confidence level for accuracy with the rule behind it, claims checked, real faults scored (misses included), and a rating with evidence for each area | We report what is and is not proven (R5, S1) |
| 2 | Click **Open the workbench**, pick *Checkout latency spike*, click **Find the cause** | Live steps, then three ranked causes. The label says GEMINI with token counts | Real Gemini use inside the product, with bounded context (R2, C) |
| 3 | Open the top hypothesis | Cited metric, trace and log items, each marked VERIFIED or FLAGGED | Conclusions linked to specific evidence (R3, S2) |
| 4 | Click **Yes, this is the cause**; note the approval buttons appear only now; click **Approve the practice run** | The proposed command is marked dry-run; nothing executes | Mandatory human approval, read-only by default (R4, S2) |
| 5 | Click **Block Unsafe Action** on the other proposal | It is recorded as blocked | The user can block proposed actions (R4) |
| 6 | Click **Check if it works again** | A before and after verdict for the affected service | Verification after approval (workflow) |
| 7 | Open the **Audit log** | Run, decision and recovery entries, each with your account | Traceability |
| 8 | In **Choose an incident**, submit an alert whose text includes `Authorization: Bearer test_FAKE_1234567890` and `jane.doe@example.com` | Both appear redacted in the telemetry shown | Secrets redacted before the model and the browser (S2) |
| 9 | Submit an alert with **no telemetry** | "No data, not investigated", and no model call | Honest missing-data handling (R5, C) |
| 10 | Submit an alert with only a few log lines | A "partial telemetry" note | Partial-data handling |
| 11 | In the repository, open `docs/EVALUATION.md` and `docs/results/` | Method, three analyzers on the same telemetry, every scenario reported including misses, faults not yet run | Evaluation with a baseline (R5, S1) |
| 12 | Run `npm run backend:test` (needs Docker) | All backend tests pass, covering Gemini 429 and 5xx retries, offline fallback, approval gate, login and public limits | Failure handling (C) |

## What to look at critically

- **Accuracy.** Read the dashboard's accuracy level and the scored-faults table. The number of scored real faults is small and misses are shown. Do not read the fixtures as evidence: they are synthetic and labelled so.
- **Baselines.** The same telemetry goes to a plain raw-log Gemini prompt and to a rule-based analyzer. Compare their ranks per fault in `docs/results/`.
- **Citation checks** prove a cited item exists and belongs to the cited service. They do not prove it supports the claim.
- **Provenance and limits:** `docs/PROVENANCE_AND_LIMITATIONS.md`. **Contribution versus the open-source demo:** `docs/CONTRIBUTION.md`. **Integration effort:** `docs/INTEGRATION_EFFORT.md`.

## If something does not work

- First request is slow: the free API is waking up. Wait about a minute.
- Daily model cap reached: the run falls back to the offline analyzer and is labelled so. This is deliberate.
- Sign-in problems: create a fresh account. Passwords are never stored in readable form and cannot be recovered.
