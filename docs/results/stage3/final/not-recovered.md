# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Not recovered**. The trouble is still there: payment-service (failed requests), api-gateway (failed requests), order-service (failed requests). A larger share of requests fails than before: order-service: 240 of 399 requests failed after the action, 240 of 400 before. |
| Request | Completed, `bbd67137-6667-4c96-aa09-ed83c4b6be72` |
| Company, environment | Test shop a607b4, lab (synthetic data) |
| Incident | `sub-f54500d8f2b04e3e`, 2026-12-28 09:36:27 UTC to still going on when reported |
| Report | 2026-12-28 09:48:28 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: 285 of 740 requests failed (before: 0%) [Q4, Q5, Q6, Q1, Q2, Q3]
- api-gateway: 285 error lines like "order-service answered 502" (before: 0) [L3, R2, R14, R20, R26, R32]
- order-service: 282 of 480 requests failed (before: 0%) [Q22, Q23, Q24, Q19, Q20, Q21]
- order-service: 286 error lines like "payment-service answered 500" (before: 0) [L1, R4, R16, R22, R28, R34]
- payment-service: 283 of 493 requests failed (before: 0%) [Q31, Q32, Q33, Q28, Q29, Q30]
- payment-service: 286 error lines like "request could not be completed" (before: 0) [L2, R6, R18, R24, R30, R36]

Investigation `1832a8c2-89ae-4b1f-95a8-a2216a28c652`, saved evidence SHA-256 `887bd2c8b68df646abd58ed2bc4b41b860d5dfab2e291b094781e14c2f761914`. The labels in brackets name items of it.

## 2. Conclusion of the investigation

*Conclusion of fixed rules.*

**Failures probably start in payment-service: it fails.** Confidence: medium (Strong evidence for payment-service; The result is preliminary, because data may still arrive (at most medium)).

- api-gateway (indirect impact): 285 affected requests, seen along api-gateway → order-service → payment-service
- order-service (direct impact): 285 affected requests, seen along order-service → payment-service

## 3. Recommendation and risk

*Recommendation of fixed rules.*

**Restart one service: payment-service.** The failures start in this service itself. When something in its memory is broken, a restart clears it. The telemetry cannot show whether the reason lies in memory or in the program.

Evidence strength: moderate: the confidence in the cause is medium, and for this kind of failure the reason for the action is at most moderate.

Risk: **medium**. Restart one service: medium risk by itself; The investigation was preliminary: data may have arrived later; 2 other service(s) depend on the target in the affected requests: api-gateway, order-service.

- The service does not answer for some seconds, so requests in this time fail
- Work that the service holds only in its memory is lost
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

Way back: Not needed: version, settings and stored data stay the same. If the service does not start again, a person has to look at it.

## 4. Decisions of people

*Decided by people.*

- Diagnosis confirmed: Failures probably start in payment-service: it fails: owner-a607b4@example.com, 2026-12-28 09:42:35 UTC
- Requested by developer-a607b4@example.com, 2026-12-28 09:42:35 UTC
- Approved by owner-a607b4@example.com, 2026-12-28 09:42:35 UTC. Reason: The evidence names one service, and a restart is short

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-a607b4@example.com, 2026-12-28 09:42:40 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Failures probably start in payment-service: it fails
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T09:11:21.471322111Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: 240 of 400 requests failed (in normal times: 0%); payment-service: 240 error lines like "request could not be completed" (in normal times: 0); api-gateway: 240 of 600 requests failed (in normal times: 0%); api-gateway: 239 error lines like "order-service answered 502" (in normal times: 0)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **succeeded**. Operator owner-a607b4@example.com, 2026-12-28 09:42:43 UTC to 2026-12-28 09:42:47 UTC, run `20f595f0-29b3-486a-8ff8-6d7450831412`. Start time of the service before: 2026-12-28T09:11:21.471322111Z, after: 2026-12-28T09:42:44.172283952Z.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Not recovered.** The trouble is still there: payment-service (failed requests), api-gateway (failed requests), order-service (failed requests). A larger share of requests fails than before: order-service: 240 of 399 requests failed after the action, 240 of 400 before.

Before: 2026-12-28 09:37:43 UTC to 09:42:43. After: 2026-12-28 09:43:02 UTC to 09:48:02. Checked by developer-a607b4@example.com, 2026-12-28 09:48:28 UTC, SHA-256 `0f7683a8515466a75c6bce90c085cbddc1dd8dad62908e710f5e608117f567c4`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1186 | 0 (0.0%) | 5 ms | 0 |
| payment-service | before | 400 | 240 (60.0%) | 5 ms | 240 |
| payment-service | after | 400 | 240 (60.0%) | 5 ms | 240 |
| api-gateway | normal times | 1779 | 0 (0.0%) | 48 ms | 0 |
| api-gateway | before | 600 | 240 (40.0%) | 35 ms | 240 |
| api-gateway | after | 600 | 240 (40.0%) | 25 ms | 240 |
| order-service | normal times | 1186 | 0 (0.0%) | 44 ms | 0 |
| order-service | before | 400 | 240 (60.0%) | 25 ms | 240 |
| order-service | after | 399 | 240 (60.2%) | 24 ms | 240 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | 240 of 400 requests failed (in normal times: 0%) | still there |
| payment-service | error lines | 240 error lines like "request could not be completed" (in normal times: 0) | 240 error lines like "request could not be completed" (in normal times: 0) | still there |
| api-gateway | failed requests | 240 of 600 requests failed (in normal times: 0%) | 240 of 600 requests failed (in normal times: 0%) | still there |
| api-gateway | error lines | 240 error lines like "order-service answered 502" (in normal times: 0) | 240 error lines like "order-service answered 502" (in normal times: 0) | still there |
| order-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | 240 of 399 requests failed (in normal times: 0%) | still there |
| order-service | error lines | 240 error lines like "payment-service answered 500" (in normal times: 0) | 240 error lines like "payment-service answered 500" (in normal times: 0) | still there |

Examples of the stored records behind this:

- record 30254 (before, 2026-12-28 09:37:44 UTC) api-gateway: order-service answered 502
- record 30255 (before, 2026-12-28 09:37:44 UTC) payment-service: request could not be completed
- record 30256 (before, 2026-12-28 09:37:44 UTC) payment-service: request could not be completed
- record 30288 (before, 2026-12-28 09:37:44 UTC) api-gateway: order-service answered 502
- record 30292 (before, 2026-12-28 09:37:46 UTC) api-gateway: order-service answered 502
- record 30293 (before, 2026-12-28 09:37:46 UTC) payment-service: request could not be completed
- record 36941 (after, 2026-12-28 09:43:02 UTC) payment-service: request could not be completed
- record 36944 (after, 2026-12-28 09:43:02 UTC) api-gateway: order-service answered 502
- record 36946 (after, 2026-12-28 09:43:02 UTC) api-gateway: order-service answered 502
- record 36947 (after, 2026-12-28 09:43:02 UTC) payment-service: request could not be completed
- record 36975 (after, 2026-12-28 09:43:04 UTC) payment-service: request could not be completed
- record 36979 (after, 2026-12-28 09:43:04 UTC) api-gateway: order-service answered 502

## 8. Remaining risks

- The trouble is not over. Investigate again.
- The service does not answer for some seconds, so requests in this time fail
- Work that the service holds only in its memory is lost
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

## 9. Limits of this report

- The telemetry still shows trouble after the action. That the action itself worked does not change this.
- The window is short: what happens later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 09:42:35 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 36254 records read; suspected cause; evidence SHA-256 887bd2c8b68df646abd58ed2bc4b41b860d5dfab2e291b094781e14c2f761914 by developer-a607b4@example.com (entry 107afd2f-98ed-48d0-9703-370fbca5bddf)
- 2026-12-28 09:42:35 UTC [confirm] Diagnosis confirmed: Failures probably start in payment-service: it fails by owner-a607b4@example.com (entry 7228ffb4-a314-42f2-9a6d-4d5c260bca5d)
- 2026-12-28 09:42:35 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request bbd67137-6667-4c96-aa09-ed83c4b6be72, investigation 1832a8c2-89ae-4b1f-95a8-a2216a28c652, evidence C1, N3, N4, Q31, Q32, L2, R6, Q33, Q28, Q29 by developer-a607b4@example.com (entry 36c9fa7b-0599-4169-8aaf-6e52635ede7e)
- 2026-12-28 09:42:35 UTC [remediation_refused] decide refused: Your role (Developer) does not allow this. Ask an owner or admin of Test shop a607b4. (code forbidden, role developer, decision approve, request bbd67137-6667-4c96-aa09-ed83c4b6be72) by developer-a607b4@example.com (entry d4e4431a-0745-4dfc-819e-f30994489171)
- 2026-12-28 09:42:35 UTC [remediation_refused] execute refused: Only an approved request can be executed, and only once. This one is: Pending approval. (code not_approved, role owner, request bbd67137-6667-4c96-aa09-ed83c4b6be72) by owner-a607b4@example.com (entry f7eabbdf-d22b-456b-a529-de31865d21aa)
- 2026-12-28 09:42:35 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request bbd67137-6667-4c96-aa09-ed83c4b6be72, investigation 1832a8c2-89ae-4b1f-95a8-a2216a28c652, risk medium. Reason: The evidence names one service, and a restart is short. Nothing was executed yet by owner-a607b4@example.com (entry 9d8fed44-379e-40f0-bba4-ba411a9e4599)
- 2026-12-28 09:42:40 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request bbd67137-6667-4c96-aa09-ed83c4b6be72: all conditions are met by developer-a607b4@example.com (entry f4bcb0ce-a294-4e0e-a256-b079bd5e99aa)
- 2026-12-28 09:42:43 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request bbd67137-6667-4c96-aa09-ed83c4b6be72, run 20f595f0-29b3-486a-8ff8-6d7450831412, approved by owner-a607b4@example.com by owner-a607b4@example.com (entry 9fc56d85-ad96-4a43-aaa3-7e6e7f856b5f)
- 2026-12-28 09:42:47 UTC [remediation_finished] Execution 20f595f0-29b3-486a-8ff8-6d7450831412 ended: the service was started again. This is not a recovery: the telemetry decides that by owner-a607b4@example.com (entry 066ef9a6-fa6c-4991-94f5-96c675eca834)
- 2026-12-28 09:42:47 UTC [remediation_refused] recovery check refused: The telemetry after the action is watched until 09:48:02 UTC. Check again at 09:48:22 UTC. (code too_early, role developer, request bbd67137-6667-4c96-aa09-ed83c4b6be72) by developer-a607b4@example.com (entry fe9b0614-2f54-449a-b80c-272182ad7d52)
- 2026-12-28 09:48:28 UTC [remediation_verified] Recovery checked with telemetry: not recovered. The trouble is still there: payment-service (failed requests), api-gateway (failed requests), order-service (failed requests). A larger share of requests fails than before: order-service: 240 of 399 requests failed after the action, 240 of 400 before. Run 20f595f0-29b3-486a-8ff8-6d7450831412, check 3a61f01c-1661-456e-8714-1c74ec2bdf1a, SHA-256 0f7683a8515466a75c6bce90c085cbddc1dd8dad62908e710f5e608117f567c4 by developer-a607b4@example.com (entry be22cabc-87df-44c2-a4e7-6afaa9c7fe8f)
