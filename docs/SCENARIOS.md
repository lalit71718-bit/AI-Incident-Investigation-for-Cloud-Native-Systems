# Fault scenarios with known root causes

Generated from `harness/faults.json` by `node harness/gen-scenarios.mjs`. 12 faults across 4 types (resource-exhaustion, dependency-failure, network, load-and-queues), injected into the OpenTelemetry Demo with its feature flags.

**Status:** none of these has been executed live yet (Docker is available, the demo has not been started). Flag names are unverified against a real demo version. Until a fault has a collected run it is listed as "not evaluated" in every evaluation report.

| Fault | Type | Flag | Root-cause service (ground truth) | Expected symptom |
|---|---|---|---|---|
| F01 | resource-exhaustion | `adServiceHighCpu` = on | ad | CPU saturation in ad |
| F02 | resource-exhaustion | `adServiceManualGc` = on | ad | GC pressure / pauses in ad |
| F03 | resource-exhaustion | `emailMemoryLeak` = on | email | memory growth in email |
| F04 | dependency-failure | `paymentServiceFailure` = on | payment | charge errors in payment |
| F05 | dependency-failure | `productCatalogFailure` = on | product-catalog | errors in product-catalog |
| F06 | dependency-failure | `cartServiceFailure` = on | cart | errors in cart |
| F07 | dependency-failure | `adServiceFailure` = on | ad | errors in ad |
| F08 | network | `paymentServiceUnreachable` = on | payment | checkout cannot reach payment |
| F09 | network | `imageSlowLoad` = 5sec | image-provider | slow responses from image-provider |
| F10 | load-and-queues | `kafkaQueueProblems` = on | kafka | queue backlog affecting consumers |
| F11 | load-and-queues | `loadGeneratorFloodHomepage` = on | frontend | traffic flood on frontend |
| F12 | load-and-queues | `recommendationServiceCacheFailure` = on | recommendation | cache failure in recommendation |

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
