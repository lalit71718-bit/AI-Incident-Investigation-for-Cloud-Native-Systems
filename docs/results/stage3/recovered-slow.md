# Remediation report: Customers cannot order

| | |
|---|---|
| **Final status** | **Recovered**. All 3 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 0 of 399 before. |
| Request | Completed, `94ce9bdc-6712-4ee6-9a85-b55555cd4772` |
| Company, environment | Test shop 28f5f2, lab (synthetic data) |
| Incident | `sub-7bb657bcb4364c1e`, 2026-12-28 08:35:28 UTC to still going on when reported |
| Report | 2026-12-28 08:47:22 UTC, from stored records only |

## 1. Observed facts

*Measured in the telemetry.*

- api-gateway: The slowest 5% of the requests took 2,383 ms or more (before: 47.15 ms) [Q4, Q5, Q6, Q1, Q2, Q3]
- order-service: The slowest 5% of the requests took 2,422 ms or more (before: 43.04 ms) [Q22, Q23, Q24, Q19, Q20, Q21]
- payment-service: The slowest 5% of the requests took 2,422 ms or more (before: 5.78 ms) [Q31, Q32, Q33, Q28, Q29, Q30]

Investigation `de7fb6fa-a63d-4a09-bb39-390aa4291241`, saved evidence SHA-256 `64f8658dd51f69e8229ad8a872803856107e69cd12b7bc7c5249a72d01135ad1`. The labels in brackets name items of it.

## 2. Conclusion of the investigation

*Conclusion of fixed rules.*

**Slow requests probably start in payment-service: it is slow.** Confidence: medium (Medium evidence for payment-service; The result is preliminary, because data may still arrive (at most medium)).

- api-gateway (indirect impact): 474 affected requests, seen along api-gateway → order-service → payment-service
- order-service (direct impact): 474 affected requests, seen along order-service → payment-service

## 3. Recommendation and risk

*Recommendation of fixed rules.*

**Restart one service: payment-service.** The extra time arises in this service itself. A restart helps when the service is stuck or worn out, not when it has too much work.

Evidence strength: weak: the confidence in the cause is medium, and for this kind of failure the reason for the action is at most weak.

Risk: **medium**. Restart one service: medium risk by itself; The investigation was preliminary: data may have arrived later; 2 other service(s) depend on the target in the affected requests: api-gateway, order-service.

- The service does not answer for some seconds, so requests in this time fail
- Work that the service holds only in its memory is lost
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back

Way back: Not needed: version, settings and stored data stay the same. If the service does not start again, a person has to look at it.

## 4. Decisions of people

*Decided by people.*

- Diagnosis confirmed: Slow requests probably start in payment-service: it is slow: owner-28f5f2@example.com, 2026-12-28 08:41:34 UTC
- Requested by developer-28f5f2@example.com, 2026-12-28 08:41:34 UTC
- Approved by owner-28f5f2@example.com, 2026-12-28 08:41:34 UTC. Reason: The evidence names one service, and a restart is short

## 5. Dry run

*Simulation, nothing was changed.*

All conditions were met: developer-28f5f2@example.com, 2026-12-28 08:41:35 UTC. AEGIS would ask the agent of the isolated test shop to restart payment-service, and wait at most 60 seconds.

- OK: A person confirmed the cause, and it comes from the newest investigation. Slow requests probably start in payment-service: it is slow
- OK: The action is on the list of actions that AEGIS may execute. Restart one service, operation "restart"
- OK: The isolated test shop is connected and knows the target. payment-service is running, started 2026-12-28T08:09:56.468523693Z
- OK: The telemetry of the last minutes still shows the trouble. payment-service: The slowest 5% of the requests took 2,425 ms or more (in normal times: 5.7 ms); api-gateway: The slowest 5% of the requests took 2,388 ms or more (in normal times: 47.08 ms); order-service: The slowest 5% of the requests took 2,425 ms or more (in normal times: 42.96 ms)
- OK: No other change runs in this environment, and the last one has been watched to its end. No other change is running or being watched

## 6. Execution

*Really executed in the isolated test shop.*

Result: **succeeded**. Operator owner-28f5f2@example.com, 2026-12-28 08:41:37 UTC to 2026-12-28 08:41:43 UTC, run `fd51827d-5290-4ec4-96b3-90fbedc616be`. Start time of the service before: 2026-12-28T08:09:56.468523693Z, after: 2026-12-28T08:41:39.699026612Z.

A successful execution is not a recovery.

## 7. Recovery check

*Conclusion from telemetry after the execution.*

**Recovered.** All 3 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 0 of 399 before.

Before: 2026-12-28 08:36:37 UTC to 08:41:37. After: 2026-12-28 08:41:58 UTC to 08:46:58. Checked by developer-28f5f2@example.com, 2026-12-28 08:47:22 UTC, SHA-256 `efe23341cb3a006b270dc0321454b58365efc7a5641f4f5c0f9c3a9db985d901`.

| Service | Window | Requests | Failed | Slowest 5% from | Error lines |
|---|---|---|---|---|---|
| payment-service | normal times | 1199 | 0 (0.0%) | 6 ms | 0 |
| payment-service | before | 399 | 0 (0.0%) | 2,425 ms | 0 |
| payment-service | after | 400 | 0 (0.0%) | 5 ms | 0 |
| api-gateway | normal times | 1799 | 0 (0.0%) | 47 ms | 0 |
| api-gateway | before | 600 | 0 (0.0%) | 2,388 ms | 0 |
| api-gateway | after | 600 | 0 (0.0%) | 26 ms | 0 |
| order-service | normal times | 1199 | 0 (0.0%) | 43 ms | 0 |
| order-service | before | 400 | 0 (0.0%) | 2,425 ms | 0 |
| order-service | after | 400 | 0 (0.0%) | 24 ms | 0 |

| Service | Signal | Before | After | Result |
|---|---|---|---|---|
| payment-service | response time | The slowest 5% of the requests took 2,425 ms or more (in normal times: 5.7 ms) | Normal again under the rules of the investigation | gone |
| api-gateway | response time | The slowest 5% of the requests took 2,388 ms or more (in normal times: 47.08 ms) | Normal again under the rules of the investigation | gone |
| order-service | response time | The slowest 5% of the requests took 2,425 ms or more (in normal times: 42.96 ms) | Normal again under the rules of the investigation | gone |

Examples of the stored records behind this:

- record 30380 (before, 2026-12-28 08:36:39 UTC) payment-service: http_request_duration_seconds = 131.21
- record 30388 (before, 2026-12-28 08:36:39 UTC) order-service: http_request_duration_seconds = 157.467
- record 30390 (before, 2026-12-28 08:36:40 UTC) api-gateway: http_request_duration_seconds = 170.607
- record 30391 (before, 2026-12-28 08:36:40 UTC) api-gateway: http_request_duration_seconds = 9.09026
- record 30567 (before, 2026-12-28 08:36:49 UTC) payment-service: http_request_duration_seconds = 150.778
- record 30577 (before, 2026-12-28 08:36:49 UTC) order-service: http_request_duration_seconds = 177.156

## 8. Remaining risks

- The reason behind the failure is not repaired by a restart. It can come back.
- A wrong version, setting or stored value stays: a restart does not repair it, and the trouble can come back
- Could not be judged (K): it sent no logs in the incident window
- Could not be judged (F): without logs, a fault of its own may stay unseen

## 9. Limits of this report

- The telemetry shows that the trouble ended after the action. It does not prove that the action was the reason.
- The window is short: trouble that returns later is not seen here.
- The data is synthetic. It comes from an isolated test shop, not from a real system.
- The root cause is a hypothesis of fixed rules that a person confirmed. It is not a proof.

## 10. Audit log

- 2026-12-28 08:41:34 UTC [investigation_run] Telemetry investigation run (2.2-scoring-1+grouping-2+timeline-1); 35582 records read; suspected cause; evidence SHA-256 64f8658dd51f69e8229ad8a872803856107e69cd12b7bc7c5249a72d01135ad1 by developer-28f5f2@example.com (entry 42af510a-8914-448e-bba0-d1d9cf3ee69b)
- 2026-12-28 08:41:34 UTC [confirm] Diagnosis confirmed: Slow requests probably start in payment-service: it is slow by owner-28f5f2@example.com (entry 81f6ba37-5daf-491a-8119-6cf4ec611f81)
- 2026-12-28 08:41:34 UTC [remediation_requested] Approval requested: Restart one service, target payment-service, environment lab, risk medium; request 94ce9bdc-6712-4ee6-9a85-b55555cd4772, investigation de7fb6fa-a63d-4a09-bb39-390aa4291241, evidence C1, N3, N4, Q31, Q32, Q33, Q28, Q29, Q30, R3 by developer-28f5f2@example.com (entry 937eaa37-0463-47a8-a714-f678812c88df)
- 2026-12-28 08:41:34 UTC [remediation_refused] decide refused: Your role (Developer) does not allow this. Ask an owner or admin of Test shop 28f5f2. by developer-28f5f2@example.com (entry 7b29648c-6de4-4f0e-8157-552032ef1a74)
- 2026-12-28 08:41:34 UTC [remediation_refused] execute refused: Only an approved request can be executed, and only once. This one is: Pending approval. by owner-28f5f2@example.com (entry 93756dbf-3d3b-4cdb-ba76-0e39ee94d274)
- 2026-12-28 08:41:34 UTC [remediation_approved] Approved: restart-service, target payment-service, environment lab, request 94ce9bdc-6712-4ee6-9a85-b55555cd4772, investigation de7fb6fa-a63d-4a09-bb39-390aa4291241, risk medium. Reason: The evidence names one service, and a restart is short. Nothing was executed yet by owner-28f5f2@example.com (entry 9d847af4-7eb3-4e45-84aa-7031a105615f)
- 2026-12-28 08:41:35 UTC [remediation_dry_run] Dry run (simulation, nothing was changed): restart-service, target payment-service, request 94ce9bdc-6712-4ee6-9a85-b55555cd4772: all conditions are met by developer-28f5f2@example.com (entry defb7a93-b91a-4fd2-b915-82c55efc92da)
- 2026-12-28 08:41:37 UTC [remediation_started] Execution started: restart-service, target payment-service, environment lab, request 94ce9bdc-6712-4ee6-9a85-b55555cd4772, run fd51827d-5290-4ec4-96b3-90fbedc616be, approved by owner-28f5f2@example.com by owner-28f5f2@example.com (entry 5006e7af-d9cd-4be2-b73e-7e4019134ee5)
- 2026-12-28 08:41:43 UTC [remediation_finished] Execution fd51827d-5290-4ec4-96b3-90fbedc616be ended: the service was started again. This is not a recovery: the telemetry decides that by owner-28f5f2@example.com (entry 27540737-2cb4-4f1c-86dd-998bef86774d)
- 2026-12-28 08:47:22 UTC [remediation_verified] Recovery checked with telemetry: recovered. All 3 abnormal signals are normal again over the whole window. payment-service: 0 of 400 requests failed after the action, 0 of 399 before. Run fd51827d-5290-4ec4-96b3-90fbedc616be, check dcfb974f-0c4c-4462-b701-8a4683843e2e, SHA-256 efe23341cb3a006b270dc0321454b58365efc7a5641f4f5c0f9c3a9db985d901 by developer-28f5f2@example.com (entry 250c75aa-8a34-42d2-a8fe-a61dab862ecf)
