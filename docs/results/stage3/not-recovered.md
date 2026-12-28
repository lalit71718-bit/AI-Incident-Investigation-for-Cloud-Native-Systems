# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Not recovered**. The trouble is still there: payment-service (failed requests), api-gateway (failed requests), order-service (failed requests). |
| Request | Completed, `85086dca-968c-4bd1-b890-11c94416e9d8` |
| Company, environment | Test shop ee493c, lab (synthetic data) |
| Incident | `sub-f343eb1d8ed9480f`, 2026-12-28 03:11:25 UTC to still going on when reported |
| Report | 2026-12-28 04:05:40 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: 284 of 740 requests failed (before: 0%) [Q4, Q5, Q6, Q1, Q2, Q3]
- api-gateway: 285 error lines like "order-service answered 502" (before: 0) [L1, R2, R14, R20, R26, R32]
- order-service: 277 of 480 requests failed (before: 0%) [Q22, Q23, Q24, Q19, Q20, Q21]
- order-service: 285 error lines like "payment-service answered 500" (before: 0) [L2, R4, R16, R22, R28, R34]
- payment-service: 280 of 480 requests failed (before: 0%) [Q31, Q32, Q33, Q28, Q29, Q30]
- payment-service: 285 error lines like "request could not be completed" (before: 0) [L3, R6, R18, R24, R30, R36]

Investigation `7a87b7fd-dab1-400c-b1f3-0a88573eeb2a`, saved evidence SHA-256 `22ef875755061b44bcc683ccd429fbc36a472b5bbc7b367f179a19f00c2ee162`. The labels in brackets name items of it.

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

- Diagnosis confirmed: Failures probably start in payment-service: it fails: owner-ee493c@example.com, 2026-12-28 03:17:31 UTC
- Requested by developer-ee493c@example.com, 2026-12-28 03:17:31 UTC
- Approved by owner-ee493c@example.com, 2026-12-28 03:17:31 UTC. Reason: The evidence names one service, and a restart is short

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-ee493c@example.com, 2026-12-28 03:17:33 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Failures probably start in payment-service: it fails
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T02:45:38.144121356Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: 240 of 400 requests failed (in normal times: 0%); payment-service: 239 error lines like "request could not be completed" (in normal times: 0); api-gateway: 240 of 600 requests failed (in normal times: 0%); api-gateway: 239 error lines like "order-service answered 502" (in normal times: 0)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **succeeded**. Operator owner-ee493c@example.com, 2026-12-28 03:17:35 UTC to 2026-12-28 03:17:39 UTC, run `be5702a3-a50c-45d2-92e7-26bcdcd47d28`. Start time of the service before: 2026-12-28T02:45:38.144121356Z, after: 2026-12-28T03:17:36.121366727Z.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Not recovered.** The trouble is still there: payment-service (failed requests), api-gateway (failed requests), order-service (failed requests).

Before: 2026-12-28 03:12:35 UTC to 03:17:35. After: 2026-12-28 03:17:54 UTC to 03:22:54. Checked by developer-ee493c@example.com, 2026-12-28 03:23:19 UTC, SHA-256 `43482a72ee7b030fe1b811e049e7045465ce16ec5a39268c7211510710e8863e`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1199 | 0 (0.0%) | 5 ms | 0 |
| payment-service | before | 400 | 240 (60.0%) | 5 ms | 240 |
| payment-service | after | 400 | 240 (60.0%) | 5 ms | 240 |
| api-gateway | normal times | 1799 | 0 (0.0%) | 33 ms | 0 |
| api-gateway | before | 600 | 240 (40.0%) | 31 ms | 240 |
| api-gateway | after | 599 | 240 (40.1%) | 40 ms | 240 |
| order-service | normal times | 1200 | 0 (0.0%) | 25 ms | 0 |
| order-service | before | 400 | 240 (60.0%) | 25 ms | 240 |
| order-service | after | 399 | 239 (59.9%) | 29 ms | 240 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | 240 of 400 requests failed (in normal times: 0%) | still there |
| payment-service | error lines | 240 error lines like "request could not be completed" (in normal times: 0) | 240 error lines like "request could not be completed" (in normal times: 0) | still there |
| api-gateway | failed requests | 240 of 600 requests failed (in normal times: 0%) | 240 of 599 requests failed (in normal times: 0%) | still there |
| api-gateway | error lines | 240 error lines like "order-service answered 502" (in normal times: 0) | 240 error lines like "order-service answered 502" (in normal times: 0) | still there |
| order-service | failed requests | 240 of 400 requests failed (in normal times: 0%) | 239 of 399 requests failed (in normal times: 0%) | still there |
| order-service | error lines | 240 error lines like "payment-service answered 500" (in normal times: 0) | 240 error lines like "payment-service answered 500" (in normal times: 0) | still there |

Examples of the stored records behind this:

- record 70575 (before, 2026-12-28 03:12:36 UTC) api-gateway: order-service answered 502
- record 70576 (before, 2026-12-28 03:12:36 UTC) payment-service: request could not be completed
- record 70579 (before, 2026-12-28 03:12:38 UTC) payment-service: request could not be completed
- record 70580 (before, 2026-12-28 03:12:36 UTC) api-gateway: http_requests_total = 4432
- record 70581 (before, 2026-12-28 03:12:36 UTC) api-gateway: http_requests_total = 2413
- record 70582 (before, 2026-12-28 03:12:36 UTC) api-gateway: http_requests_total = 395
- record 77268 (after, 2026-12-28 03:17:54 UTC) api-gateway: order-service answered 502
- record 77271 (after, 2026-12-28 03:17:54 UTC) payment-service: request could not be completed
- record 77299 (after, 2026-12-28 03:17:56 UTC) payment-service: request could not be completed
- record 77301 (after, 2026-12-28 03:17:56 UTC) api-gateway: order-service answered 502
- record 77336 (after, 2026-12-28 03:17:56 UTC) api-gateway: http_requests_total = 4604
- record 77337 (after, 2026-12-28 03:17:56 UTC) api-gateway: http_requests_total = 2626

## 8. Remaining risks

- The trouble is not proven to be over. Keep watching, and investigate again.
- The service does not answer for some seconds, so requests in this time fail
- Work that the service holds only in its memory is lost
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

## 9. Limits of this report

- The telemetry shows that the trouble ended after the action. It does not prove that the action was the reason.
- The window is short: trouble that returns later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 03:17:31 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 36722 records read; suspected cause; evidence SHA-256 22ef875755061b44bcc683ccd429fbc36a472b5bbc7b367f179a19f00c2ee162 by developer-ee493c@example.com (entry 7ceb76fa-8430-42ba-8721-b005a5bcfa17)
- 2026-12-28 03:17:31 UTC [confirm] Diagnosis confirmed: Failures probably start in payment-service: it fails by owner-ee493c@example.com (entry f83a7979-ed5a-4e11-9cd0-5570633744c0)
- 2026-12-28 03:17:31 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request 85086dca-968c-4bd1-b890-11c94416e9d8, investigation 7a87b7fd-dab1-400c-b1f3-0a88573eeb2a, evidence C1, N3, N4, Q31, Q32, L3, R6, Q33, Q28, Q29 by developer-ee493c@example.com (entry 9cd872f0-4db7-47eb-af3b-9df1d079a183)
- 2026-12-28 03:17:31 UTC [remediation_refused] decide refused: Your role (Developer) does not allow this. Ask an owner or admin of Test shop ee493c. by developer-ee493c@example.com (entry c05aefb9-9fd4-4735-88b7-9a4faeb1489a)
- 2026-12-28 03:17:31 UTC [remediation_refused] execute refused: Only an approved request can be executed, and only once. This one is: Pending approval. by owner-ee493c@example.com (entry 38c3acfd-766a-4918-aaae-f796dd41cc4a)
- 2026-12-28 03:17:31 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request 85086dca-968c-4bd1-b890-11c94416e9d8, investigation 7a87b7fd-dab1-400c-b1f3-0a88573eeb2a, risk medium. Reason: The evidence names one service, and a restart is short. Nothing was executed yet by owner-ee493c@example.com (entry 309ce0ad-6cd4-4ca7-a9c8-6b690eb74b5a)
- 2026-12-28 03:17:33 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request 85086dca-968c-4bd1-b890-11c94416e9d8: all conditions are met by developer-ee493c@example.com (entry 3a9d9cbc-08e9-4f6a-836c-e536bc45eb3c)
- 2026-12-28 03:17:35 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request 85086dca-968c-4bd1-b890-11c94416e9d8, run be5702a3-a50c-45d2-92e7-26bcdcd47d28, approved by owner-ee493c@example.com by owner-ee493c@example.com (entry 17a093ff-5a75-4c76-8bda-b8695e22bf4f)
- 2026-12-28 03:17:39 UTC [remediation_finished] Execution be5702a3-a50c-45d2-92e7-26bcdcd47d28 ended: the service was started again. This is not a recovery: the telemetry decides that by owner-ee493c@example.com (entry e3e9f144-af14-4039-8db6-e8a89ad82385)
- 2026-12-28 03:23:19 UTC [remediation_verified] Recovery checked with telemetry: not recovered. The trouble is still there: payment-service (failed requests), api-gateway (failed requests), order-service (failed requests). Run be5702a3-a50c-45d2-92e7-26bcdcd47d28, check ced32636-ac47-4659-8d7e-f5b1c7290624, SHA-256 43482a72ee7b030fe1b811e049e7045465ce16ec5a39268c7211510710e8863e by developer-ee493c@example.com (entry 8916b5d6-29ac-46ed-a2ae-fd919b7df3e0)
