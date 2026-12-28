# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Insufficient evidence**. Missing telemetry is not a recovery. Not enough data after the action for: payment-service (failed requests), payment-service (error lines), api-gateway (failed requests), api-gateway (error lines), order-service (failed requests), order-service (error lines). No telemetry up to the end of the window from: payment-service, api-gateway, order-service. |
| Request | Completed, `186a1992-33aa-4fee-a808-855a281d2a48` |
| Company, environment | Test shop 40709e, lab (synthetic data) |
| Incident | `sub-604788908d0a4f1c`, 2026-12-28 09:36:27 UTC to still going on when reported |
| Report | 2026-12-28 09:48:28 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: 285 of 740 requests failed (before: 0%) [Q4, Q5, Q6, Q1, Q2, Q3]
- api-gateway: 286 error lines like "order-service answered 502" (before: 0) [L2, R2, R14, R20, R26, R32]
- order-service: 279 of 480 requests failed (before: 0%) [Q22, Q23, Q24, Q19, Q20, Q21]
- order-service: 286 error lines like "payment-service answered 500" (before: 0) [L3, R4, R16, R22, R28, R34]
- payment-service: 277 of 480 requests failed (before: 0%) [Q31, Q32, Q33, Q28, Q29, Q30]
- payment-service: 287 error lines like "request could not be completed" (before: 0) [L1, R6, R18, R24, R30, R36]

Investigation `65ca624b-29b4-4625-b9b2-de0ea9b33008`, saved evidence SHA-256 `0f210b3af0d934de38043299a571a661fc0ea7e6c431191b1aa745eae8a2b642`. The labels in brackets name items of it.

## 2. Conclusion of the investigation

*Conclusion of fixed rules.*

**Failures probably start in payment-service: it fails.** Confidence: medium (Strong evidence for payment-service; The result is preliminary, because data may still arrive (at most medium)).

- api-gateway (indirect impact): 286 affected requests, seen along api-gateway → order-service → payment-service
- order-service (direct impact): 286 affected requests, seen along order-service → payment-service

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

- Diagnosis confirmed: Failures probably start in payment-service: it fails: owner-40709e@example.com, 2026-12-28 09:42:35 UTC
- Requested by developer-40709e@example.com, 2026-12-28 09:42:35 UTC
- Approved by owner-40709e@example.com, 2026-12-28 09:42:35 UTC. Reason: The evidence names one service, and a restart is short

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-40709e@example.com, 2026-12-28 09:42:39 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Failures probably start in payment-service: it fails
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T09:11:27.800096094Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: 240 of 400 requests failed (in normal times: 0%); payment-service: 239 error lines like "request could not be completed" (in normal times: 0); api-gateway: 240 of 600 requests failed (in normal times: 0%); api-gateway: 239 error lines like "order-service answered 502" (in normal times: 0)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **succeeded**. Operator owner-40709e@example.com, 2026-12-28 09:42:43 UTC to 2026-12-28 09:42:46 UTC, run `8ca0baec-8c81-48a2-921d-8caa53be16e8`. Start time of the service before: 2026-12-28T09:11:27.800096094Z, after: 2026-12-28T09:42:44.038680305Z.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Insufficient evidence.** Missing telemetry is not a recovery. Not enough data after the action for: payment-service (failed requests), payment-service (error lines), api-gateway (failed requests), api-gateway (error lines), order-service (failed requests), order-service (error lines). No telemetry up to the end of the window from: payment-service, api-gateway, order-service.

Before: 2026-12-28 09:37:43 UTC to 09:42:43. After: 2026-12-28 09:43:01 UTC to 09:48:01. Checked by developer-40709e@example.com, 2026-12-28 09:48:28 UTC, SHA-256 `60dc071d5638f395ddb8faf22225f8b284f9c670d6b02d8cb6bcf9040362d7cf`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1173 | 0 (0.0%) | 5 ms | 0 |
| payment-service | before | 400 | 240 (60.0%) | 5 ms | 240 |
| payment-service | after | 0 | 0 | – | 0 |
| api-gateway | normal times | 1759 | 0 (0.0%) | 46 ms | 0 |
| api-gateway | before | 600 | 240 (40.0%) | 36 ms | 240 |
| api-gateway | after | 0 | 0 | – | 0 |
| order-service | normal times | 1172 | 0 (0.0%) | 41 ms | 0 |
| order-service | before | 400 | 240 (60.0%) | 25 ms | 240 |
| order-service | after | 0 | 0 | – | 0 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | Not enough telemetry after the action to judge this | not measured |
| payment-service | error lines | 240 error lines like "request could not be completed" (in normal times: 0) | Not enough telemetry after the action to judge this | not measured |
| api-gateway | failed requests | 240 of 600 requests failed (in normal times: 0%) | Not enough telemetry after the action to judge this | not measured |
| api-gateway | error lines | 240 error lines like "order-service answered 502" (in normal times: 0) | Not enough telemetry after the action to judge this | not measured |
| order-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | Not enough telemetry after the action to judge this | not measured |
| order-service | error lines | 240 error lines like "payment-service answered 500" (in normal times: 0) | Not enough telemetry after the action to judge this | not measured |

Examples of the stored records behind this:

- record 30120 (before, 2026-12-28 09:37:43 UTC) payment-service: request could not be completed
- record 30151 (before, 2026-12-28 09:37:43 UTC) api-gateway: order-service answered 502
- record 30153 (before, 2026-12-28 09:37:44 UTC) api-gateway: order-service answered 502
- record 30154 (before, 2026-12-28 09:37:44 UTC) payment-service: request could not be completed
- record 30157 (before, 2026-12-28 09:37:45 UTC) payment-service: request could not be completed
- record 30186 (before, 2026-12-28 09:37:45 UTC) api-gateway: order-service answered 502

## 8. Remaining risks

- It is not known whether the trouble is over. Keep watching, and check again when there is more telemetry.
- The service does not answer for some seconds, so requests in this time fail
- Work that the service holds only in its memory is lost
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

## 9. Limits of this report

- The telemetry is not enough to say what happened to the trouble after the action. This result shows neither a recovery nor a failure of the action.
- The window is short: what happens later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 09:42:35 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 36174 records read; suspected cause; evidence SHA-256 0f210b3af0d934de38043299a571a661fc0ea7e6c431191b1aa745eae8a2b642 by developer-40709e@example.com (entry 5237579f-754b-4da6-a306-f3f65880d50f)
- 2026-12-28 09:42:35 UTC [confirm] Diagnosis confirmed: Failures probably start in payment-service: it fails by owner-40709e@example.com (entry 55360c76-4551-42a6-8b73-68d27c5a27dd)
- 2026-12-28 09:42:35 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request 186a1992-33aa-4fee-a808-855a281d2a48, investigation 65ca624b-29b4-4625-b9b2-de0ea9b33008, evidence C1, N3, N4, Q31, Q32, L1, R6, Q33, Q28, Q29 by developer-40709e@example.com (entry 1d89736a-2b0e-4bce-b57f-e38fdced475e)
- 2026-12-28 09:42:35 UTC [remediation_refused] decide refused: Your role (Developer) does not allow this. Ask an owner or admin of Test shop 40709e. (code forbidden, role developer, decision approve, request 186a1992-33aa-4fee-a808-855a281d2a48) by developer-40709e@example.com (entry 5cefade3-0dfd-4cfd-aa7e-4153e44b5658)
- 2026-12-28 09:42:35 UTC [remediation_refused] execute refused: Only an approved request can be executed, and only once. This one is: Pending approval. (code not_approved, role owner, request 186a1992-33aa-4fee-a808-855a281d2a48) by owner-40709e@example.com (entry 9c7fcc3d-e60f-4337-b8ac-0940dde69f67)
- 2026-12-28 09:42:35 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request 186a1992-33aa-4fee-a808-855a281d2a48, investigation 65ca624b-29b4-4625-b9b2-de0ea9b33008, risk medium. Reason: The evidence names one service, and a restart is short. Nothing was executed yet by owner-40709e@example.com (entry d84c5e40-5751-4327-99e2-54a383872263)
- 2026-12-28 09:42:39 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request 186a1992-33aa-4fee-a808-855a281d2a48: all conditions are met by developer-40709e@example.com (entry ec8fa550-2987-4a8f-9f02-4ddb1a84c0ce)
- 2026-12-28 09:42:43 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request 186a1992-33aa-4fee-a808-855a281d2a48, run 8ca0baec-8c81-48a2-921d-8caa53be16e8, approved by owner-40709e@example.com by owner-40709e@example.com (entry e72e824f-621c-49c9-a20a-c27d64617cc2)
- 2026-12-28 09:42:46 UTC [remediation_finished] Execution 8ca0baec-8c81-48a2-921d-8caa53be16e8 ended: the service was started again. This is not a recovery: the telemetry decides that by owner-40709e@example.com (entry c4ae8cc8-c0c1-4292-bbe4-3b226f7a5626)
- 2026-12-28 09:42:47 UTC [remediation_refused] recovery check refused: The telemetry after the action is watched until 09:48:01 UTC. Check again at 09:48:21 UTC. (code too_early, role developer, request 186a1992-33aa-4fee-a808-855a281d2a48) by developer-40709e@example.com (entry 917215ae-3d0a-417e-a835-29a020de9051)
- 2026-12-28 09:48:28 UTC [remediation_verified] Recovery checked with telemetry: insufficient evidence. Missing telemetry is not a recovery. Not enough data after the action for: payment-service (failed requests), payment-service (error lines), api-gateway (failed requests), api-gateway (error lines), order-service (failed requests), order-service (error lines). No telemetry up to the end of the window from: payment-service, api-gateway, order-service. Run 8ca0baec-8c81-48a2-921d-8caa53be16e8, check 5627f293-a811-4e7c-8cfd-747cebf44aec, SHA-256 60dc071d5638f395ddb8faf22225f8b284f9c670d6b02d8cb6bcf9040362d7cf by developer-40709e@example.com (entry 46488dbc-6cf8-46ea-acbc-f5c043f00b56)
