# 40-hour execution tracker

Started on 27 December 2026, during Stage 2.1. Hours are **not** filled in: nobody recorded them, and guessed hours would be worthless. Commits show what was done and when. The team adds its own hours in the last column.

Status words: **Done** = built and checked, with the check named. **Open** = not done or not checked.

## Stage 1: Core Platform

| Work | Status | Proof | Hours (team) |
|---|---|---|---|
| Login, companies, roles, invitations | Done | `backend/tests/test_tenancy.py`, `test_auth.py` | |
| Investigation, evidence check, approval, audit log | Done | backend tests | |
| Staging: website, API and database | Done | Addresses checked without signing in, 27 December | |
| Signed-in checks on staging (create a company, run an investigation) | Open | Needs a person with a staging account | |

## Stage 2.1: Better Data Collection

| Work | Status | Proof | Hours (team) |
|---|---|---|---|
| Audit of what existed | Done | No live telemetry intake existed: only pasted text, an alert webhook and a local collector script | |
| Database tables | Done | Migration 008, on PostgreSQL 16 and 18.7 | |
| Intake of logs, metrics and traces | Done | `test_otlp.py`, `test_telemetry.py` | |
| Company separation and connection keys | Done | `test_telemetry.py`, `test_tenancy.py`, browser check with two companies | |
| Four-service test shop with Collector and Jaeger | Done | `lab/check.py`: 23 of 23 checks | |
| Telemetry page | Done | Browser check: 15 of 15 | |
| AEGIS stopped while data is sent | Done | One order sent during the stop arrived complete after the restart | |
| Documentation | Done | [TELEMETRY.md](TELEMETRY.md), [lab/README.md](../lab/README.md) | |
| Deploy to staging | Open | Needs approval | |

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
| 10 | Stage 1 still works | Pass, one known test issue | 606 backend tests on PostgreSQL 16; on 18.7, 605 pass and the already known `test_connections_are_reused` fails ([details](STAGING_ACCEPTANCE.md)) |

All of this ran on one development machine with synthetic traffic. Nothing here shows how AEGIS behaves with a real company's traffic.

## Stages 2.2, 2.3, 3 and 4

Not started. See [ROADMAP.md](ROADMAP.md).
