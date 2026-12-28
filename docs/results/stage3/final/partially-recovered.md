# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Partially recovered**. Part of the trouble is over or less, but trouble remains: payment-service (error lines), api-gateway (error lines), order-service (error lines), payment-service (failed requests), api-gateway (failed requests), order-service (failed requests). |
| Request | Completed, `582c6096-f592-433e-a8bd-49b813324d40` |
| Company, environment | Test shop d9b069, lab (synthetic data) |
| Incident | `sub-0ee3d3d3ac5f4df6`, 2026-12-28 09:36:27 UTC to still going on when reported |
| Report | 2026-12-28 09:48:28 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: 284 of 740 requests failed (before: 0%) [Q4, Q5, Q6, Q1, Q2, Q3]
- api-gateway: 285 error lines like "order-service answered 502" (before: 0) [L1, R2, R14, R20, R26, R32]
- order-service: 282 of 480 requests failed (before: 0%) [Q22, Q23, Q24, Q19, Q20, Q21]
- order-service: 285 error lines like "payment-service answered 500" (before: 0) [L2, R4, R16, R22, R28, R34]
- payment-service: 282 of 480 requests failed (before: 0%) [Q31, Q32, Q33, Q28, Q29, Q30]
- payment-service: 285 error lines like "request could not be completed" (before: 0) [L3, R6, R18, R24, R30, R36]

Investigation `d7ae942a-917d-4b8c-909c-3782866e3777`, saved evidence SHA-256 `d7919db1bea6831857465ecceff19f2ce141742ff64f9fe51607b7140d5a55b3`. The labels in brackets name items of it.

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

- Diagnosis confirmed: Failures probably start in payment-service: it fails: owner-d9b069@example.com, 2026-12-28 09:42:35 UTC
- Requested by developer-d9b069@example.com, 2026-12-28 09:42:35 UTC
- Approved by owner-d9b069@example.com, 2026-12-28 09:42:35 UTC. Reason: The evidence names one service, and a restart is short

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-d9b069@example.com, 2026-12-28 09:42:39 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Failures probably start in payment-service: it fails
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T09:11:15.694985916Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: 240 of 400 requests failed (in normal times: 0%); payment-service: 239 error lines like "request could not be completed" (in normal times: 0); api-gateway: 240 of 600 requests failed (in normal times: 0%); api-gateway: 239 error lines like "order-service answered 502" (in normal times: 0)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **succeeded**. Operator owner-d9b069@example.com, 2026-12-28 09:42:43 UTC to 2026-12-28 09:42:47 UTC, run `b834463f-976e-490a-ac30-9873d029f798`. Start time of the service before: 2026-12-28T09:11:15.694985916Z, after: 2026-12-28T09:42:44.209507549Z.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Partially recovered.** Part of the trouble is over or less, but trouble remains: payment-service (error lines), api-gateway (error lines), order-service (error lines), payment-service (failed requests), api-gateway (failed requests), order-service (failed requests).

Before: 2026-12-28 09:37:43 UTC to 09:42:43. After: 2026-12-28 09:43:02 UTC to 09:48:02. Checked by developer-d9b069@example.com, 2026-12-28 09:48:28 UTC, SHA-256 `64453dd2bdb4caf17b4c3098054156fc6b312ec925fcf7b9cb2ae79337c30bcd`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1199 | 0 (0.0%) | 5 ms | 0 |
| payment-service | before | 400 | 240 (60.0%) | 5 ms | 240 |
| payment-service | after | 400 | 80 (20.0%) | 5 ms | 80 |
| api-gateway | normal times | 1779 | 0 (0.0%) | 46 ms | 0 |
| api-gateway | before | 600 | 240 (40.0%) | 35 ms | 240 |
| api-gateway | after | 600 | 80 (13.3%) | 24 ms | 80 |
| order-service | normal times | 1199 | 0 (0.0%) | 40 ms | 0 |
| order-service | before | 400 | 240 (60.0%) | 25 ms | 240 |
| order-service | after | 399 | 80 (20.1%) | 24 ms | 80 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | 80 of 400 requests failed (in normal times: 0%) | improved |
| payment-service | error lines | 240 error lines like "request could not be completed" (in normal times: 0) | 80 error lines like "request could not be completed" (in normal times: 0) | still there |
| api-gateway | failed requests | 240 of 600 requests failed (in normal times: 0%) | 80 of 600 requests failed (in normal times: 0%) | improved |
| api-gateway | error lines | 240 error lines like "order-service answered 502" (in normal times: 0) | 80 error lines like "order-service answered 502" (in normal times: 0) | still there |
| order-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | 80 of 399 requests failed (in normal times: 0%) | improved |
| order-service | error lines | 240 error lines like "payment-service answered 500" (in normal times: 0) | 80 error lines like "payment-service answered 500" (in normal times: 0) | still there |

Examples of the stored records behind this:

- record 30361 (before, 2026-12-28 09:37:44 UTC) api-gateway: order-service answered 502
- record 30363 (before, 2026-12-28 09:37:44 UTC) api-gateway: order-service answered 502
- record 30366 (before, 2026-12-28 09:37:44 UTC) payment-service: request could not be completed
- record 30367 (before, 2026-12-28 09:37:44 UTC) payment-service: request could not be completed
- record 30399 (before, 2026-12-28 09:37:46 UTC) api-gateway: order-service answered 502
- record 30401 (before, 2026-12-28 09:37:46 UTC) payment-service: request could not be completed
- record 37010 (after, 2026-12-28 09:43:02 UTC) payment-service: request could not be completed
- record 37039 (after, 2026-12-28 09:43:02 UTC) api-gateway: order-service answered 502
- record 37074 (after, 2026-12-28 09:43:06 UTC) payment-service: request could not be completed
- record 37112 (after, 2026-12-28 09:43:07 UTC) payment-service: http_requests_total = 23
- record 37113 (after, 2026-12-28 09:43:07 UTC) payment-service: http_requests_total = 5
- record 37119 (after, 2026-12-28 09:43:06 UTC) api-gateway: order-service answered 502

## 8. Remaining risks

- Trouble remains. Keep watching, and investigate again.
- The service does not answer for some seconds, so requests in this time fail
- Work that the service holds only in its memory is lost
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

## 9. Limits of this report

- The telemetry shows an improvement after the action, but trouble remains. This is not a complete recovery, and it does not prove that the action was the reason for the improvement.
- The window is short: what happens later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 09:42:35 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 36257 records read; suspected cause; evidence SHA-256 d7919db1bea6831857465ecceff19f2ce141742ff64f9fe51607b7140d5a55b3 by developer-d9b069@example.com (entry 64027a1d-2d6f-48ad-b604-e607ce0332ea)
- 2026-12-28 09:42:35 UTC [confirm] Diagnosis confirmed: Failures probably start in payment-service: it fails by owner-d9b069@example.com (entry 66609fc1-4914-48e3-a433-6e523ac89998)
- 2026-12-28 09:42:35 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request 582c6096-f592-433e-a8bd-49b813324d40, investigation d7ae942a-917d-4b8c-909c-3782866e3777, evidence C1, N3, N4, Q31, Q32, L3, R6, Q33, Q28, Q29 by developer-d9b069@example.com (entry b0e0fad5-fa34-4c2a-8dc9-7d865e386126)
- 2026-12-28 09:42:35 UTC [remediation_refused] decide refused: Your role (Developer) does not allow this. Ask an owner or admin of Test shop d9b069. (code forbidden, role developer, decision approve, request 582c6096-f592-433e-a8bd-49b813324d40) by developer-d9b069@example.com (entry 2e4b2d62-a2c8-4158-adda-ea721fce5f1a)
- 2026-12-28 09:42:35 UTC [remediation_refused] execute refused: Only an approved request can be executed, and only once. This one is: Pending approval. (code not_approved, role owner, request 582c6096-f592-433e-a8bd-49b813324d40) by owner-d9b069@example.com (entry f2053dcc-5956-4bb7-b011-c2c141577c33)
- 2026-12-28 09:42:35 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request 582c6096-f592-433e-a8bd-49b813324d40, investigation d7ae942a-917d-4b8c-909c-3782866e3777, risk medium. Reason: The evidence names one service, and a restart is short. Nothing was executed yet by owner-d9b069@example.com (entry 409f650f-3d59-44f5-b4ed-9215b3c79fc1)
- 2026-12-28 09:42:39 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request 582c6096-f592-433e-a8bd-49b813324d40: all conditions are met by developer-d9b069@example.com (entry e0ac6d8c-06e6-420e-b9ee-179779642f75)
- 2026-12-28 09:42:43 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request 582c6096-f592-433e-a8bd-49b813324d40, run b834463f-976e-490a-ac30-9873d029f798, approved by owner-d9b069@example.com by owner-d9b069@example.com (entry 9bb54fb1-2793-431f-a96f-c0c30915c71f)
- 2026-12-28 09:42:47 UTC [remediation_finished] Execution b834463f-976e-490a-ac30-9873d029f798 ended: the service was started again. This is not a recovery: the telemetry decides that by owner-d9b069@example.com (entry 09fd4180-2980-4f15-a2f8-80214bce9f32)
- 2026-12-28 09:42:47 UTC [remediation_refused] recovery check refused: The telemetry after the action is watched until 09:48:02 UTC. Check again at 09:48:22 UTC. (code too_early, role developer, request 582c6096-f592-433e-a8bd-49b813324d40) by developer-d9b069@example.com (entry a98c4130-8fb6-41bb-9aff-8b881d2cffd7)
- 2026-12-28 09:48:28 UTC [remediation_verified] Recovery checked with telemetry: partially recovered. Part of the trouble is over or less, but trouble remains: payment-service (error lines), api-gateway (error lines), order-service (error lines), payment-service (failed requests), api-gateway (failed requests), order-service (failed requests). Run b834463f-976e-490a-ac30-9873d029f798, check aa90ceb0-5d27-4c39-9022-18fc4173db08, SHA-256 64453dd2bdb4caf17b4c3098054156fc6b312ec925fcf7b9cb2ae79337c30bcd by developer-d9b069@example.com (entry 676371b6-50b2-45f7-a7d0-4f479ac53956)
