# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Recovered**. All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before. |
| Request | Completed, `9b14d362-da91-49ca-8a86-2ff4ae2c2d3f` |
| Company, environment | Test shop ee493c, lab (synthetic data) |
| Incident | `sub-15a91d95d74547d9`, 2026-12-28 02:38:26 UTC to still going on when reported |
| Report | 2026-12-28 04:05:40 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: 332 of 860 requests failed (before: 0%) [Q4, Q5, Q6, Q1, Q2, Q3]
- api-gateway: 335 error lines like "order-service answered 502" (before: 0) [L2, R2, R14, R20, R26, R32]
- order-service: 334 of 574 requests failed (before: 0%) [Q22, Q23, Q24, Q19, Q20, Q21]
- order-service: 335 error lines like "payment-service answered 500" (before: 0) [L3, R4, R16, R22, R28, R34]
- payment-service: 329 of 560 requests failed (before: 0%) [Q31, Q32, Q33, Q28, Q29, Q30]
- payment-service: 336 error lines like "request could not be completed" (before: 0) [L1, R6, R18, R24, R30, R36]

Investigation `1276d033-f676-4b56-af80-dc10b2591f57`, saved evidence SHA-256 `8679e74baff753f688bbcc8ddb5c87408bdba91ee98f06e0a152e33f929a7779`. The labels in brackets name items of it.

## 2. Conclusion of the investigation

*Conclusion of fixed rules.*

**Failures probably start in payment-service: it fails.** Confidence: medium (Strong evidence for payment-service; The result is preliminary, because data may still arrive (at most medium)).

- api-gateway (indirect impact): 336 affected requests, seen along api-gateway → order-service → payment-service
- order-service (direct impact): 336 affected requests, seen along order-service → payment-service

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

- Diagnosis confirmed: Failures probably start in payment-service: it fails: owner-ee493c@example.com, 2026-12-28 02:45:34 UTC
- Requested by developer-ee493c@example.com, 2026-12-28 02:45:34 UTC
- Approved by owner-ee493c@example.com, 2026-12-28 02:45:34 UTC. Reason: The evidence names one service, and a restart is short

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-ee493c@example.com, 2026-12-28 02:45:36 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Failures probably start in payment-service: it fails
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T02:12:00.745825933Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: 240 of 400 requests failed (before: 0%); payment-service: 238 error lines like "request could not be completed" (before: 0); api-gateway: 240 of 600 requests failed (before: 0%); api-gateway: 238 error lines like "order-service answered 502" (before: 0)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **succeeded**. Operator owner-ee493c@example.com, 2026-12-28 02:45:37 UTC to 2026-12-28 02:45:41 UTC, run `9b6ba2cf-be33-49bb-ace5-7215eb9c7d1d`. Start time of the service before: 2026-12-28T02:12:00.745825933Z, after: 2026-12-28T02:45:38.144121356Z.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Recovered.** All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before.

Before: 2026-12-28 02:40:37 UTC to 02:45:37. After: 2026-12-28 02:45:56 UTC to 02:50:56. Checked by developer-ee493c@example.com, 2026-12-28 02:51:20 UTC, SHA-256 `c49efcc942c822ccb4a57dbb498fce7babafb9bb23c72cc016d0aea25e886d04`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1199 | 0 (0.0%) | 5 ms | 0 |
| payment-service | before | 400 | 240 (60.0%) | 5 ms | 239 |
| payment-service | after | 400 | 0 (0.0%) | 5 ms | 0 |
| api-gateway | normal times | 1799 | 0 (0.0%) | 39 ms | 0 |
| api-gateway | before | 600 | 240 (40.0%) | 36 ms | 239 |
| api-gateway | after | 600 | 0 (0.0%) | 25 ms | 0 |
| order-service | normal times | 1199 | 0 (0.0%) | 25 ms | 0 |
| order-service | before | 400 | 240 (60.0%) | 30 ms | 239 |
| order-service | after | 400 | 0 (0.0%) | 25 ms | 0 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | failed requests | 240 of 400 requests failed (before: 0%) | Normal again under the rules of the investigation | gone |
| payment-service | error lines | 239 error lines like "request could not be completed" (before: 0) | No log lines. The service writes hardly any in normal times, and its requests were measured | gone |
| api-gateway | failed requests | 240 of 600 requests failed (before: 0%) | Normal again under the rules of the investigation | gone |
| api-gateway | error lines | 239 error lines like "order-service answered 502" (before: 0) | Normal again under the rules of the investigation | gone |
| order-service | failed requests | 240 of 400 requests failed (before: 0%) | Normal again under the rules of the investigation | gone |
| order-service | error lines | 239 error lines like "payment-service answered 500" (before: 0) | Normal again under the rules of the investigation | gone |

Examples of the stored records behind this:

- record 32765 (before, 2026-12-28 02:40:38 UTC) payment-service: request could not be completed
- record 32802 (before, 2026-12-28 02:40:38 UTC) api-gateway: order-service answered 502
- record 32807 (before, 2026-12-28 02:40:39 UTC) api-gateway: order-service answered 502
- record 32809 (before, 2026-12-28 02:40:39 UTC) payment-service: request could not be completed
- record 32839 (before, 2026-12-28 02:40:41 UTC) payment-service: request could not be completed
- record 32841 (before, 2026-12-28 02:40:41 UTC) api-gateway: order-service answered 502

## 8. Remaining risks

- The reason behind the failure is not repaired by a restart. It can come back.
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

## 9. Limits of this report

- The telemetry shows that the trouble ended after the action. It does not prove that the action was the reason.
- The window is short: trouble that returns later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 02:45:34 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 37549 records read; suspected cause; evidence SHA-256 8679e74baff753f688bbcc8ddb5c87408bdba91ee98f06e0a152e33f929a7779 by developer-ee493c@example.com (entry 4510eefa-2cc3-4db5-a6f2-d392de10bc3b)
- 2026-12-28 02:45:34 UTC [confirm] Diagnosis confirmed: Failures probably start in payment-service: it fails by owner-ee493c@example.com (entry a64824f8-0be2-4c38-94b6-7c4b1b3ffde9)
- 2026-12-28 02:45:34 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request 9b14d362-da91-49ca-8a86-2ff4ae2c2d3f, investigation 1276d033-f676-4b56-af80-dc10b2591f57, evidence C1, N3, N4, Q31, Q32, L1, R6, Q33, Q28, Q29 by developer-ee493c@example.com (entry 9e50dc6f-4312-46a3-a8ea-295f3f969b6a)
- 2026-12-28 02:45:34 UTC [remediation_refused] decide refused: Your role (Developer) does not allow this. Ask an owner or admin of Test shop ee493c. by developer-ee493c@example.com (entry 1915af6d-75be-4cef-899f-118037dfed95)
- 2026-12-28 02:45:34 UTC [remediation_refused] execute refused: Only an approved request can be executed, and only once. This one is: Pending approval. by owner-ee493c@example.com (entry 5a5ce180-a663-4666-b295-98054a992f4a)
- 2026-12-28 02:45:34 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request 9b14d362-da91-49ca-8a86-2ff4ae2c2d3f, investigation 1276d033-f676-4b56-af80-dc10b2591f57, risk medium. Reason: The evidence names one service, and a restart is short. Nothing was executed yet by owner-ee493c@example.com (entry f4f5a532-1fa4-4c55-88cb-a111d3e85cd9)
- 2026-12-28 02:45:36 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request 9b14d362-da91-49ca-8a86-2ff4ae2c2d3f: all conditions are met by developer-ee493c@example.com (entry ac06d20f-f1da-4bee-bd8a-e89c93466bb3)
- 2026-12-28 02:45:37 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request 9b14d362-da91-49ca-8a86-2ff4ae2c2d3f, run 9b6ba2cf-be33-49bb-ace5-7215eb9c7d1d, approved by owner-ee493c@example.com by owner-ee493c@example.com (entry 03f866e1-f969-4e20-a828-30c69d54c468)
- 2026-12-28 02:45:41 UTC [remediation_finished] Execution 9b6ba2cf-be33-49bb-ace5-7215eb9c7d1d ended: the service was started again. This is not a recovery: the telemetry decides that by owner-ee493c@example.com (entry 71eb6967-311e-498d-924e-e2fcf3613131)
- 2026-12-28 02:51:20 UTC [remediation_verified] Recovery checked with telemetry: recovered. All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before. Run 9b6ba2cf-be33-49bb-ace5-7215eb9c7d1d, check 89444e4e-7085-45ce-aa44-9958530038c5, SHA-256 c49efcc942c822ccb4a57dbb498fce7babafb9bb23c72cc016d0aea25e886d04 by developer-ee493c@example.com (entry 03a2a4dd-03fc-415e-a67d-0537e8fe5c5a)
