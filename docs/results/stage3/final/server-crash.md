# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Recovered**. All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before. |
| Request | Failed, `a10b7bc3-a6f0-4f00-b2f8-ce82993c8a99` |
| Company, environment | Test shop b625bb, lab (synthetic data) |
| Incident | `sub-d87952b13c6b446f`, 2026-12-28 09:41:57 UTC to still going on when reported |
| Report | 2026-12-28 09:54:49 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: 282 of 719 requests failed (before: 0%) [Q4, Q5, Q6, Q1, Q2, Q3]
- api-gateway: 286 error lines like "order-service answered 502" (before: 0) [L1, R2, R14, R20, R26, R32]
- order-service: 278 of 479 requests failed (before: 0%) [Q22, Q23, Q24, Q19, Q20, Q21]
- order-service: 286 error lines like "payment-service answered 500" (before: 0) [L2, R4, R16, R22, R28, R34]
- payment-service: 281 of 480 requests failed (before: 0%) [Q31, Q32, Q33, Q28, Q29, Q30]
- payment-service: 286 error lines like "request could not be completed" (before: 0) [L3, R6, R18, R24, R30, R36]

Investigation `d2fd5580-153b-402f-8c8a-70134bc91eaa`, saved evidence SHA-256 `c0bcf4924c1405bb593938460c34cabe53c0ecdd39b418e08f6f786ce69370ea`. The labels in brackets name items of it.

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

- Diagnosis confirmed: Failures probably start in payment-service: it fails: owner-b625bb@example.com, 2026-12-28 09:48:05 UTC
- Requested by developer-b625bb@example.com, 2026-12-28 09:48:05 UTC
- Approved by owner-b625bb@example.com, 2026-12-28 09:48:05 UTC. Reason: The evidence names one service

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-b625bb@example.com, 2026-12-28 09:48:07 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Failures probably start in payment-service: it fails
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T09:16:15.284172665Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: 240 of 400 requests failed (in normal times: 0%); payment-service: 239 error lines like "request could not be completed" (in normal times: 0); api-gateway: 239 of 599 requests failed (in normal times: 0%); api-gateway: 239 error lines like "order-service answered 502" (in normal times: 0)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **unknown**. Operator owner-b625bb@example.com, 2026-12-28 09:48:09 UTC to 2026-12-28 09:49:09 UTC, run `1c719343-901b-4e10-9e10-4f4019d0d98e`. AEGIS stopped before the end was recorded. The restart may have happened. Its deadline, 09:49:09 UTC, counts as the end.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Recovered.** All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before.

Before: 2026-12-28 09:43:09 UTC to 09:48:09. After: 2026-12-28 09:49:24 UTC to 09:54:24. Checked by developer-b625bb@example.com, 2026-12-28 09:54:49 UTC, SHA-256 `984663ea0a5fd5e7809dcd9d41913c4676e410a618127d57c02a7ac3aee4ce44`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1199 | 0 (0.0%) | 5 ms | 0 |
| payment-service | before | 400 | 240 (60.0%) | 5 ms | 240 |
| payment-service | after | 400 | 0 (0.0%) | 5 ms | 0 |
| api-gateway | normal times | 1798 | 0 (0.0%) | 46 ms | 0 |
| api-gateway | before | 599 | 240 (40.1%) | 25 ms | 240 |
| api-gateway | after | 600 | 0 (0.0%) | 25 ms | 0 |
| order-service | normal times | 1199 | 0 (0.0%) | 40 ms | 0 |
| order-service | before | 399 | 240 (60.2%) | 24 ms | 240 |
| order-service | after | 400 | 0 (0.0%) | 25 ms | 0 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | Normal again under the rules of the investigation | gone |
| payment-service | error lines | 240 error lines like "request could not be completed" (in normal times: 0) | No log lines. The service writes hardly any in normal times, and its requests were measured | gone |
| api-gateway | failed requests | 240 of 599 requests failed (in normal times: 0%) | Normal again under the rules of the investigation | gone |
| api-gateway | error lines | 240 error lines like "order-service answered 502" (in normal times: 0) | Normal again under the rules of the investigation | gone |
| order-service | failed requests | 240 of 399 requests failed (in normal times: 0%) | Normal again under the rules of the investigation | gone |
| order-service | error lines | 240 error lines like "payment-service answered 500" (in normal times: 0) | Normal again under the rules of the investigation | gone |

Examples of the stored records behind this:

- record 30867 (before, 2026-12-28 09:43:10 UTC) api-gateway: order-service answered 502
- record 30868 (before, 2026-12-28 09:43:10 UTC) payment-service: request could not be completed
- record 30871 (before, 2026-12-28 09:43:11 UTC) api-gateway: order-service answered 502
- record 30872 (before, 2026-12-28 09:43:11 UTC) payment-service: request could not be completed
- record 30918 (before, 2026-12-28 09:43:12 UTC) payment-service: request could not be completed
- record 30921 (before, 2026-12-28 09:43:12 UTC) api-gateway: order-service answered 502

## 8. Remaining risks

- The reason behind the failure is not repaired by a restart. It can come back.
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

## 9. Limits of this report

- The telemetry shows that the trouble ended after the action. It does not prove that the action was the reason.
- The window is short: trouble that returns later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 09:48:04 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 36242 records read; suspected cause; evidence SHA-256 c0bcf4924c1405bb593938460c34cabe53c0ecdd39b418e08f6f786ce69370ea by developer-b625bb@example.com (entry 44acf938-67ce-4667-9cc1-3a4098b7088e)
- 2026-12-28 09:48:05 UTC [confirm] Diagnosis confirmed: Failures probably start in payment-service: it fails by owner-b625bb@example.com (entry 92a7c7c5-3ccc-469f-a927-de6032ae25c8)
- 2026-12-28 09:48:05 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request a10b7bc3-a6f0-4f00-b2f8-ce82993c8a99, investigation d2fd5580-153b-402f-8c8a-70134bc91eaa, evidence C1, N3, N4, Q31, Q32, L3, R6, Q33, Q28, Q29 by developer-b625bb@example.com (entry 0a51fcc8-85ba-4549-b526-70a2e50c57eb)
- 2026-12-28 09:48:05 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request a10b7bc3-a6f0-4f00-b2f8-ce82993c8a99, investigation d2fd5580-153b-402f-8c8a-70134bc91eaa, risk medium. Reason: The evidence names one service. Nothing was executed yet by owner-b625bb@example.com (entry a82cb483-d9de-493c-b2bd-35f44defb82b)
- 2026-12-28 09:48:07 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request a10b7bc3-a6f0-4f00-b2f8-ce82993c8a99: all conditions are met by developer-b625bb@example.com (entry 8da00733-f997-4293-8384-6637bde8a29d)
- 2026-12-28 09:48:09 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request a10b7bc3-a6f0-4f00-b2f8-ce82993c8a99, run 1c719343-901b-4e10-9e10-4f4019d0d98e, approved by owner-b625bb@example.com by owner-b625bb@example.com (entry 7cc37897-458a-4db2-847c-e3ad5e6db9ff)
- 2026-12-28 09:49:50 UTC [remediation_finished] Execution 1c719343-901b-4e10-9e10-4f4019d0d98e ended: result not known: AEGIS stopped before the end was recorded. The restart may have happened. Its deadline, 09:49:09 UTC, counts as the end. by AEGIS (entry c7716683-48c1-4be4-9956-c6466820b5f1)
- 2026-12-28 09:49:50 UTC [remediation_refused] recovery check refused: The telemetry after the action is watched until 09:54:24 UTC. Check again at 09:54:44 UTC. (code too_early, role developer, request a10b7bc3-a6f0-4f00-b2f8-ce82993c8a99) by developer-b625bb@example.com (entry 48d14312-e144-4243-877d-6f60715cecf3)
- 2026-12-28 09:54:49 UTC [remediation_verified] Recovery checked with telemetry: recovered. All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before. Run 1c719343-901b-4e10-9e10-4f4019d0d98e, check 57915aa9-072c-49b2-85de-17b982a82e18, SHA-256 984663ea0a5fd5e7809dcd9d41913c4676e410a618127d57c02a7ac3aee4ce44 by developer-b625bb@example.com (entry 735b0791-9563-4244-a9cb-d392703f973c)
