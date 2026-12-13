# Our contribution and the problem it addresses

> **WITHDRAWN (13 December 2026): do not quote the real-fault accuracy figures below.** The test setup had broken the `product-catalog` service in most runs, so they measure that setup, not AEGIS. A new batch with no-fault control windows is being measured.

Requirements R1 (bottleneck, own contribution) and R3 (more than pasting raw logs).

## The bottleneck

During an incident an on-call engineer has to move from an alert to a probable cause across metrics, traces and logs from many services. The slow part is not seeing the data; it is deciding which few items matter, across services, in a limited time, and then deciding whether to trust a suggestion. The shortlist has to be fast, checkable and honest about uncertainty.

**Evidence status, stated plainly:** this is the team's framing of the problem from the PS 02 brief and our own experience of microservice debugging. We have **not** yet collected a cited SRE source or practitioner statement that confirms it. The questions prepared for that are in `docs/PRACTITIONER_FEEDBACK.md`. Until real answers are recorded there, this section is a hypothesis, not a substantiated finding.

## What we built on, and what is ours

| Component | Whose |
|---|---|
| OpenTelemetry Demo (microservices app, load generator, feature flags, collector, Jaeger, Prometheus, Grafana) | **Open source (OpenTelemetry project).** We run it unmodified except for a local memory-limit override and use its own feature flags to inject faults. |
| Google Gemini and Google ADK | Third-party services and libraries we call. |
| Fault catalog of 12 scenarios mapped to demo flags, with true root causes (`harness/faults.json`, `docs/SCENARIOS.md`) | Ours |
| Fault runner and collector: inject, wait, pull a bounded window of metrics, traces and logs, write a provenance-stamped incident (`harness/`) | Ours |
| Investigation pipeline: intake, bounded window, redaction, context control, analysis, evidence audit (`backend/app/`) | Ours |
| Citation verifier: every claim must cite telemetry items, and each citation is checked to exist and to belong to the cited service | Ours |
| Human-in-the-loop gate, dry-run recovery proposals, recovery check, append-only audit log | Ours |
| Evaluation tooling: ground-truth scoring, raw-log Gemini baseline, rule-based baseline, citation validity | Ours |
| Login, public-deployment abuse controls, platform confidence dashboard | Ours |

## Why this is more than pasting raw logs or repeating alerts

1. **Bounded, redacted context.** Secrets and personal identifiers are removed before the model and before the browser, and the amount sent is capped, so cost does not grow with the telemetry volume.
2. **Cross-signal evidence.** A hypothesis must cite specific metric, trace, log and event items. Claims without verifiable citations are flagged and shown as such.
3. **Honest degraded modes.** No data means no model call and a clear "not investigated". Partial data is labelled. A model failure falls back to a labelled offline analyzer and is never reported as a model result.
4. **Human decides.** Nothing is executed. A person must confirm a diagnosis before an action can even be approved, and the approval is recorded with their account.
5. **Measured against baselines.** The same telemetry goes to a plain "paste raw logs into Gemini" prompt and to a rule-based analyzer, and scores are reported including misses.

**The claim that item 5 shows AEGIS to be better is not supported.** On 10 scored faults AEGIS reached top-3 in 20% of them, against 10% for the raw-log baseline and 10% for the rule-based analyzer; with one fault worth 10 points that gap is not significant, and all three are far below the 75% target. What is demonstrated today is verifiability, safety gating and traceability, not accuracy. See `docs/EVALUATION.md` for current numbers.
