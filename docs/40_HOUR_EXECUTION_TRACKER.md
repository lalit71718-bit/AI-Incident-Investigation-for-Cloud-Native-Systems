# 40-hour execution tracker

Started on 27 December 2026, during Stage 2.1. Hours are **not** filled in: nobody recorded them, and guessed hours would be worthless. Commits show what was done and when. The team adds its own hours in the last column.

Status words: **Done** = built and checked, with the check named. **Open** = not done or not checked.

## Stage 1: Core Platform

| Work | Status | Proof | Hours (team) |
|---|---|---|---|
| Login, companies, roles, invitations | Done | `backend/tests/test_tenancy.py`, `test_auth.py` | |
| Investigation, evidence check, approval, audit log | Done | backend tests | |
| Staging: website, API and database | Done | Addresses checked without signing in, 27 December | |
| Signed-in checks on staging (create a company, run an investigation) | Done | With Stage 2.1: 22 sign-in, 20 company and 9 Stage 1 checks, [milestone record](milestones/STAGE_2_1_FINAL_VERIFICATION.md#d-final-test-results) | |

## Stage 2.1: Better Data Collection

**Passed staging validation on 27 December 2026**, commit `797153c`. Results, limits and open points: [milestone record](milestones/STAGE_2_1_FINAL_VERIFICATION.md).

| Work | Status | Proof | Hours (team) |
|---|---|---|---|
| Audit of what existed | Done | No live telemetry intake existed: only pasted text, an alert webhook and a local collector script | |
| Database tables | Done | Migration 008, on PostgreSQL 16 and 18.7 | |
| Intake of logs, metrics and traces | Done | `test_otlp.py`, `test_telemetry.py` | |
| Company separation and connection keys | Done | `test_telemetry.py`, `test_tenancy.py`, browser check with two companies | |
| Four-service test shop with Collector and Jaeger | Done | `lab/check.py`: 23 of 23 checks | |
| Telemetry page | Done | Browser check: 18 of 18 | |
| AEGIS stopped while data is sent | Done | One order sent during the stop arrived complete after the restart | |
| Documentation | Done | [TELEMETRY.md](TELEMETRY.md), [lab/README.md](../lab/README.md) | |
| Four faults found by the audit before deployment | Done | Table below | |
| Deploy to staging | Done | API on Render, migrations 008 and 009 on Neon, website as a protected Vercel Preview | |
| Verify on staging | Done | 110 of 110 checks, [milestone record](milestones/STAGE_2_1_FINAL_VERIFICATION.md) | |
| Main staging address on the new version | Open | It still shows the previous version `6d612da`; needs approval | |

### Faults found before deployment

| Fault | Before | Now | Test |
|---|---|---|---|
| A small request could use up the memory | A 51 KB request stopped the API in a 512 MB container | Refused; the worst request tried needs 252 MB | `test_telemetry_limits.py`, container test |
| Storage limits did not hold | Limit 1,000, stored 40,001; bytes were not limited | Exact, in records and bytes, also with 8 writers at once | `test_telemetry_limits.py` |
| A full company stayed full | Expired records were deleted only when another company sent data | Deleted without incoming data, and first of all when a company is full | `test_telemetry_limits.py` |
| Invented keys blocked real senders | 1,200 invented keys: real sender refused | 3,000 invented keys: every request of the real sender accepted | `test_telemetry_limits.py`, container test |
| Hiding secrets was slow for some texts (found while fixing) | 30,000 letters took over a second, growing with the square of the length | 200,000 letters take under 0.1 seconds | `test_redaction_speed.py` |
| One request could keep the API busy for minutes (found while fixing) | A large part shared by 10,000 records was worked on 10,000 times: about 9 minutes, estimated from 100 records | Refused within a second | `test_telemetry_limits.py` |
| Requests without a stated length had no size limit (found while fixing; sign-in too) | Read without end | 413 after 256 KB | `test_public.py` |

### The ten acceptance criteria

| # | Criterion | Result | Shown by |
|---|---|---|---|
| 1 | Structured logs are taken in | Pass | `lab/check.py`, tests |
| 2 | Prometheus-compatible metrics are available | Pass | `lab/check.py`: health, CPU, memory, requests, latency, 4xx, 5xx, database connections |
| 3 | Distributed traces are collected | Pass | `lab/check.py`: 25 of 25 orders; the compared trace has the same 8 spans in Jaeger |
| 4 | Trace ids connect logs and spans | Pass | `lab/check.py`, tests |
| 5 | Data belongs to the right company | Pass | Tests; the company comes from the key, never from the data |
| 6 | No access across companies | Pass | Tests for every address; browser check |
| 7 | Data can be explored | Pass | Telemetry page and API |
| 8 | Invalid data is handled safely | Pass | Tests; bad requests to the running system |
| 9 | Failures are visible | Pass | "Refused in the last 24 hours" on the page |
| 10 | Stage 1 still works | Pass, one known test issue | 690 backend tests on PostgreSQL 16; on 18.7, 689 pass and the already known `test_connections_are_reused` fails ([details](STAGING_ACCEPTANCE.md)) |

The proofs in this table come from one development machine. The main functions were then checked on staging; the backend, overload and limit tests were not repeated there. All traffic was synthetic. Nothing here shows how AEGIS behaves with a real company's traffic.

## Stage 2.2: Investigation Intelligence

Steps 0 to 7 are done on a development machine; nothing is deployed. Results, the acceptance checklist and open points: [milestone record](milestones/STAGE_2_2_IMPLEMENTATION.md). The owner accepted the stage on 28 December 2026 at commit `f4e5cca`, with the missed S05 target as a known limitation.

## Stage 3: Remediation and Recovery

Implemented and tested on a development machine; nothing is deployed. The owner accepted the stage on 28 December 2026 at commit `d25d134`, with the known limits in the record. Results, limits and corrections: [milestone record](milestones/STAGE_3_IMPLEMENTATION.md).

## Stages 2.3 and 4

Stage 4 is not started. Stage 2.3 was deferred and then started on 28 December 2026 by decision of the owner: [AI_AGENT.md](AI_AGENT.md). See [ROADMAP.md](ROADMAP.md).
