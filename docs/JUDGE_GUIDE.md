# Judge guide: a 10-minute walk through AEGIS

> **WITHDRAWN (13 December 2026): do not quote the real-fault accuracy figures below.** The test setup had broken the `product-catalog` service in most runs, so they measure that setup, not AEGIS. **Current result (13 December): AEGIS top-3 3 of 10, top-1 1 of 10; see [eval-live-round2.md](results/eval-live-round2.md).**

Live site: https://aegis-incident-investigation.vercel.app. Source: this repository. The free API sleeps when idle, so open the site a few minutes early.

This guide is for the **live site** and its older way: pasted text with Gemini, shown with the built-in samples. The live site follows `main`. To show the live site with real programs that break, use the [three demo websites](../lab/demo-sites/README.md). It has no test shop of its own, so the investigation of stored telemetry and the repair are shown locally: see the [mentor demo](DEMO_SCRIPT.md#mentor-demo-in-10-minutes).

AEGIS is a decision-support prototype. The live site does not run actions and is not production-ready. Where something is unproven, the platform says so. This guide points at exactly that.

## Before you start

1. Open the site and click **Open platform**.
2. **Create account** with any email and a password of 10+ characters. Use a password you use nowhere else. (Or use the shared reviewer login, if the team gave you one.)
3. Create a company with an invented name. Every company has its own workspace.

Every step has its own page in the menu on the left. The bar **Incident** at the top says which incident all pages show. The samples are in the list of that bar, under "Samples".

## The walk-through

| # | Do this | You should see | Requirement it shows |
|---|---|---|---|
| 1 | Open the **Dashboard**, tab **Platform confidence** | A confidence level for accuracy with the rule behind it, real faults scored (misses included), and under **Details** the checked claims and a rating with evidence for each area | We report what is and is not proven (R5, S1) |
| 2 | Click **Open the incidents**, pick *Checkout latency spike* in the bar **Incident**, click **Find the cause**, and open **Investigation** | Live steps, then the ranked causes. Below, "How AEGIS worked" names Gemini and its model, with the number of tokens | Real Gemini use inside the product, with bounded context (R2, C) |
| 3 | Select the first cause, then open **Proof** | Cited metric, trace and log items, each marked VERIFIED or FLAGGED | Conclusions linked to specific evidence (R3, S2) |
| 4 | Open **Your decision** and click **Yes, this is the cause**; note that the approval buttons appear only now; click **Approve the practice run** | The command is shown as a "Dry-run preview"; nothing is executed | Mandatory human approval, read-only by default (R4, S2) |
| 5 | On the same page, paste a line of newer data, for example `10:20:00 [span] paymentservice: payment.Charge = 90`, and click **Check if it works again** | A before and after verdict for the affected service | Verification after approval (workflow) |
| 6 | Pick another sample, find and confirm its cause, then click **Stop it, not safe** | "Blocked and recorded. No action taken." | The user can block proposed actions (R4) |
| 7 | Open **Audit log**, and pick *Checkout latency spike* again in the bar **Incident** (the log shows one incident at a time) | Run, decision and recovery entries, each with your account | Traceability |
| 8 | On **Incident**, click **Report a problem yourself**, "I paste text". Put `Authorization: Bearer test_FAKE_1234567890` and `jane.doe@example.com` into a line of the telemetry. Save it and click **Find the cause** | On **Proof**, both appear redacted | Secrets redacted before the model and the browser (S2) |
| 9 | Report another one, and leave the telemetry empty | "No data, not investigated", and no model call | Honest missing-data handling (R5, C) |
| 10 | Report another one with only a few log lines | A "Partial telemetry" note on **Investigation** | Partial-data handling |
| 11 | In the repository, open `docs/EVALUATION.md` and `docs/results/` | Method, three analyzers on the same telemetry, every scenario reported including misses, faults not yet run | Evaluation with a baseline (R5, S1) |
| 12 | Run `npm run backend:test` (needs Docker) | All backend tests pass, covering Gemini 429 and 5xx retries, offline fallback, approval gate, login and public limits | Failure handling (C) |

## What to look at critically

- **Accuracy.** On the Dashboard, tab **Platform confidence**, read the accuracy level and the scored-faults table. The number of scored real faults is small and misses are shown. Do not read the fixtures as evidence: they are synthetic and labelled so.
- **Baselines.** The same telemetry goes to a plain raw-log Gemini prompt and to a rule-based analyzer. Compare their ranks per fault in `docs/results/`.
- **Citation checks** prove a cited item exists and belongs to the cited service. They do not prove it supports the claim.
- **Provenance and limits:** `docs/PROVENANCE_AND_LIMITATIONS.md`. **Contribution versus the open-source demo:** `docs/CONTRIBUTION.md`. **Integration effort:** `docs/INTEGRATION_EFFORT.md`.

## If something does not work

- First request is slow: the free API is waking up. Wait about a minute.
- Daily model cap reached: the run falls back to the offline analyzer and is labelled so. This is deliberate.
- Sign-in problems: create a fresh account. Passwords are never stored in readable form and cannot be recovered.
