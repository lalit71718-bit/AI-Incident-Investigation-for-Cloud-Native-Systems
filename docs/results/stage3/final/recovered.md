# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Recovered**. All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before. |
| Request | Completed, `e9d27f9e-893e-4bd4-ad44-f56290b043dc` |
| Company, environment | Test shop e51665, lab (synthetic data) |
| Incident | `sub-f29cc83766a643ef`, 2026-12-28 09:36:27 UTC to still going on when reported |
| Report | 2026-12-28 09:48:28 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: 282 of 719 requests failed (before: 0%) [Q4, Q5, Q6, Q1, Q2, Q3]
- api-gateway: 285 error lines like "order-service answered 502" (before: 0) [L1, R2, R14, R20, R26, R32]
- order-service: 285 of 493 requests failed (before: 0%) [Q22, Q23, Q24, Q19, Q20, Q21]
- order-service: 285 error lines like "payment-service answered 500" (before: 0) [L2, R4, R16, R22, R28, R34]
- payment-service: 286 of 493 requests failed (before: 0%) [Q31, Q32, Q33, Q28, Q29, Q30]
- payment-service: 285 error lines like "request could not be completed" (before: 0) [L3, R6, R18, R24, R30, R36]

Investigation `8a1bd4b4-2b5d-4013-8fc1-ca2a9e59e913`, saved evidence SHA-256 `403090de9ecd661faf7c323e0d9d52fbfec37740d129fb61aef2f49688f0cb14`. The labels in brackets name items of it.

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

- Diagnosis confirmed: Failures probably start in payment-service: it fails: owner-e51665@example.com, 2026-12-28 09:42:35 UTC
- Requested by developer-e51665@example.com, 2026-12-28 09:42:35 UTC
- Approved by owner-e51665@example.com, 2026-12-28 09:42:35 UTC. Reason: The evidence names one service, and a restart is short

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-e51665@example.com, 2026-12-28 09:42:40 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Failures probably start in payment-service: it fails
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T09:11:09.597821901Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: 240 of 400 requests failed (in normal times: 0%); payment-service: 240 error lines like "request could not be completed" (in normal times: 0); api-gateway: 240 of 599 requests failed (in normal times: 0%); api-gateway: 240 error lines like "order-service answered 502" (in normal times: 0)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **succeeded**. Operator owner-e51665@example.com, 2026-12-28 09:42:44 UTC to 2026-12-28 09:42:47 UTC, run `612da7bc-35c3-4a50-afaf-cc857d582922`. Start time of the service before: 2026-12-28T09:11:09.597821901Z, after: 2026-12-28T09:42:44.860259935Z.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Recovered.** All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before.

Before: 2026-12-28 09:37:44 UTC to 09:42:44. After: 2026-12-28 09:43:02 UTC to 09:48:02. Checked by developer-e51665@example.com, 2026-12-28 09:48:28 UTC, SHA-256 `18c18fa1f230de1c1d7ee38fdd2e942edf04b7469ee02ec718740da8f876b581`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1200 | 0 (0.0%) | 6 ms | 0 |
| payment-service | before | 400 | 240 (60.0%) | 5 ms | 240 |
| payment-service | after | 400 | 0 (0.0%) | 5 ms | 0 |
| api-gateway | normal times | 1799 | 0 (0.0%) | 47 ms | 0 |
| api-gateway | before | 599 | 239 (39.9%) | 35 ms | 240 |
| api-gateway | after | 600 | 0 (0.0%) | 24 ms | 0 |
| order-service | normal times | 1200 | 0 (0.0%) | 44 ms | 0 |
| order-service | before | 400 | 240 (60.0%) | 25 ms | 240 |
| order-service | after | 400 | 0 (0.0%) | 24 ms | 0 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | Normal again under the rules of the investigation | gone |
| payment-service | error lines | 240 error lines like "request could not be completed" (in normal times: 0) | No log lines. The service writes hardly any in normal times, and its requests were measured | gone |
| api-gateway | failed requests | 239 of 599 requests failed (in normal times: 0%) | Normal again under the rules of the investigation | gone |
| api-gateway | error lines | 240 error lines like "order-service answered 502" (in normal times: 0) | Normal again under the rules of the investigation | gone |
| order-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | Normal again under the rules of the investigation | gone |
| order-service | error lines | 240 error lines like "payment-service answered 500" (in normal times: 0) | Normal again under the rules of the investigation | gone |

Examples of the stored records behind this:

- record 30462 (before, 2026-12-28 09:37:44 UTC) payment-service: request could not be completed
- record 30492 (before, 2026-12-28 09:37:44 UTC) api-gateway: order-service answered 502
- record 30494 (before, 2026-12-28 09:37:44 UTC) payment-service: request could not be completed
- record 30496 (before, 2026-12-28 09:37:44 UTC) api-gateway: order-service answered 502
- record 30499 (before, 2026-12-28 09:37:46 UTC) payment-service: request could not be completed
- record 30530 (before, 2026-12-28 09:37:46 UTC) api-gateway: order-service answered 502

## 8. Remaining risks

- The reason behind the failure is not repaired by a restart. It can come back.
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

## 9. Limits of this report

- The telemetry shows that the trouble ended after the action. It does not prove that the action was the reason.
- The window is short: trouble that returns later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 09:42:35 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 36260 records read; suspected cause; evidence SHA-256 403090de9ecd661faf7c323e0d9d52fbfec37740d129fb61aef2f49688f0cb14 by developer-e51665@example.com (entry 1f1b5436-7125-44da-aa73-0237f4105ade)
- 2026-12-28 09:42:35 UTC [confirm] Diagnosis confirmed: Failures probably start in payment-service: it fails by owner-e51665@example.com (entry 066ab7ae-7d59-4fec-8196-d6cd1db4ccd2)
- 2026-12-28 09:42:35 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request e9d27f9e-893e-4bd4-ad44-f56290b043dc, investigation 8a1bd4b4-2b5d-4013-8fc1-ca2a9e59e913, evidence C1, N3, N4, Q31, Q32, L3, R6, Q33, Q28, Q29 by developer-e51665@example.com (entry 22cd805a-2af2-4a0c-b6e5-be36b8bca290)
- 2026-12-28 09:42:35 UTC [remediation_refused] decide refused: Your role (Developer) does not allow this. Ask an owner or admin of Test shop e51665. (code forbidden, role developer, decision approve, request e9d27f9e-893e-4bd4-ad44-f56290b043dc) by developer-e51665@example.com (entry 081413e6-d139-4e94-a032-d6ef24211fde)
- 2026-12-28 09:42:35 UTC [remediation_refused] execute refused: Only an approved request can be executed, and only once. This one is: Pending approval. (code not_approved, role owner, request e9d27f9e-893e-4bd4-ad44-f56290b043dc) by owner-e51665@example.com (entry c8321781-9a6c-4429-a17b-7bc9a5fd88b6)
- 2026-12-28 09:42:35 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request e9d27f9e-893e-4bd4-ad44-f56290b043dc, investigation 8a1bd4b4-2b5d-4013-8fc1-ca2a9e59e913, risk medium. Reason: The evidence names one service, and a restart is short. Nothing was executed yet by owner-e51665@example.com (entry 992de726-1585-490c-ad26-8d6893086d33)
- 2026-12-28 09:42:40 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request e9d27f9e-893e-4bd4-ad44-f56290b043dc: all conditions are met by developer-e51665@example.com (entry 3db01f9a-f77f-4fbf-a9bf-4ccef30ebaea)
- 2026-12-28 09:42:44 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request e9d27f9e-893e-4bd4-ad44-f56290b043dc, run 612da7bc-35c3-4a50-afaf-cc857d582922, approved by owner-e51665@example.com by owner-e51665@example.com (entry 15c802ad-2f6a-4ce3-82fa-f032e32fe627)
- 2026-12-28 09:42:47 UTC [remediation_finished] Execution 612da7bc-35c3-4a50-afaf-cc857d582922 ended: the service was started again. This is not a recovery: the telemetry decides that by owner-e51665@example.com (entry 72288e95-2797-477d-af09-303b3411d0da)
- 2026-12-28 09:42:47 UTC [remediation_refused] recovery check refused: The telemetry after the action is watched until 09:48:02 UTC. Check again at 09:48:22 UTC. (code too_early, role developer, request e9d27f9e-893e-4bd4-ad44-f56290b043dc) by developer-e51665@example.com (entry a50727d9-46e5-4f46-a2cf-dd3f0161f833)
- 2026-12-28 09:48:28 UTC [remediation_verified] Recovery checked with telemetry: recovered. All 6 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 240 of 400 before. Run 612da7bc-35c3-4a50-afaf-cc857d582922, check ebe1de39-d996-4ee1-bd8a-4178e1b3f79f, SHA-256 18c18fa1f230de1c1d7ee38fdd2e942edf04b7469ee02ec718740da8f876b581 by developer-e51665@example.com (entry 1e1042cc-88d9-42cd-8c2f-162a3aadd380)
