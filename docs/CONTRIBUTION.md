# Our contribution and the problem it addresses

> **WITHDRAWN (13 December 2026): do not quote the real-fault accuracy figures below.** The test setup had broken the `product-catalog` service in most runs, so they measure that setup, not AEGIS. **Current result (13 December): AEGIS top-3 3 of 10, top-1 1 of 10; see [eval-live-round2.md](results/eval-live-round2.md).**

Requirements R1 (bottleneck, own contribution) and R3 (more than pasting raw logs).

## The bottleneck

During an incident an on-call engineer has to move from an alert to a probable cause across metrics, traces and logs from many services. The slow part is not seeing the data; it is deciding which few items matter, across services, in a limited time, and then deciding whether to trust a suggestion. The shortlist has to be fast, checkable and honest about uncertainty.

**What an SRE source supports.** Google's *Site Reliability Engineering* book, chapter [Effective Troubleshooting](https://sre.google/sre-book/effective-troubleshooting/), describes troubleshooting as forming possible causes from telemetry, logs and system knowledge and then testing them: "we iteratively hypothesize potential causes for the failure and try to test those hypotheses". It names metrics, logs and request tracing as places to look and warns about misleading correlations. The chapter [Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/) separates the symptom (what is broken) from the cause (why). That is the shape AEGIS follows: ranked hypotheses, each tied to evidence a person can test.

**What it does not support.** The book does not say that this narrowing is the slowest part of an incident, or that AI suggestions help with it, and it advises mitigating first in a major outage. The claim about where the time goes is still the team's own framing from the PS 02 brief; no practitioner has confirmed it (questions prepared in `docs/PRACTITIONER_FEEDBACK.md`).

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
4. **Human decides.** A person must confirm a diagnosis before an action can even be approved, and the approval is recorded with their account. The only action that can really run is a restart in our own isolated test shop (Stage 3); everything else is a dry run.
5. **Measured against baselines.** The same telemetry goes to a plain "paste raw logs into Gemini" prompt and to a rule-based analyzer, and scores are reported including misses.

**The claim that item 5 shows AEGIS to be better is not supported.** On 10 scored faults AEGIS reached top-3 in 20% of them, against 10% for the raw-log baseline and 10% for the rule-based analyzer; with one fault worth 10 points that gap is not significant, and all three are far below the 75% target. What is demonstrated today is verifiability, safety gating and traceability, not accuracy. See `docs/EVALUATION.md` for current numbers.
