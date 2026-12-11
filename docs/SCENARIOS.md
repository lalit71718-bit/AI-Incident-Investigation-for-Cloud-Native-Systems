# Fault scenarios with known root causes

Generated from `harness/faults.json` by `node harness/gen-scenarios.mjs`. 12 faults across 4 types (resource-exhaustion, dependency-failure, network, load-and-queues), injected into the OpenTelemetry Demo with its feature flags.

**Status:** flag names and variants were checked against the OpenTelemetry Demo source (commit ac5145a, 2026-12-10) with `npm run harness:check-flags`. That is a static check: **no fault has been executed live yet** (the demo has not been started). Until a fault has a collected run it is listed as "not evaluated" in every evaluation report. F10 (Kafka) needs the full demo, not the minimal one, and its ground truth is the throttled `fraud-detection` consumer, not Kafka itself.

| Fault | Type | Flag | Root-cause service (ground truth) | Expected symptom |
|---|---|---|---|---|
| F01 | resource-exhaustion | `adHighCpu` = on | ad | CPU saturation in ad |
| F02 | resource-exhaustion | `adManualGc` = on | ad | GC pressure / pauses in ad |
| F03 | resource-exhaustion | `emailMemoryLeak` = 100x | email | memory growth in email |
| F04 | dependency-failure | `paymentFailure` = 100% | payment | charge errors in payment |
| F05 | dependency-failure | `productCatalogFailure` = on | product-catalog | errors in product-catalog |
| F06 | dependency-failure | `cartFailure` = 100% | cart | errors in cart |
| F07 | dependency-failure | `adFailure` = on | ad | errors in ad |
| F08 | network | `paymentUnreachable` = on | payment | checkout cannot reach payment |
| F09 | network | `imageSlowLoad` = 5sec | image-provider | slow responses from image-provider |
| F10 | load-and-queues | `kafkaQueueProblems` = 5sec | fraud-detection | consumer lag: fraud-detection throttled while consuming from kafka (needs the full demo, not minimal) |
| F11 | load-and-queues | `loadGeneratorFloodHomepage` = on | frontend | traffic flood on frontend |
| F12 | load-and-queues | `recommendationCacheFailure` = on | recommendation | cache failure in recommendation |

## What a correct investigation should show

For every fault the scorer only checks that the root-cause service appears in the top 1 / top 3 ranked services. A good investigation additionally cites, from the bounded window:

- logs, metrics or spans **from the root-cause service itself** that show the expected symptom (column above), and
- the neutral change event ("Feature flag configuration changed"), which does not name the fault;
- not only symptoms in callers such as `frontend` or `checkout`, which are downstream effects.

Evidence is checked mechanically (the cited item must exist and belong to the cited service); whether it truly supports the claim is a human judgement in the workbench.

## Coverage and limits

- Types covered: resource-exhaustion, dependency-failure, network, load-and-queues. Four types on one demo application is a narrow coverage, not a general claim.
- Faults are single-cause and injected one at a time; concurrent faults, cascading failures and slow-burn degradations are not covered.
- Ground truth is the injected service name, not a human-labelled causal chain.
- The OpenTelemetry Demo is an open-source reference application, not a production system.

## Run status (2026-12-11)

Collected and scored: F01, F02, F04, F05, F06, F07, F08, F09, F11, F12. Not evaluated: F03 (memory leak; the collector has no memory metrics) and F10 (Kafka queue; needs the full demo). Results: `docs/results/eval-live-all.md`.
