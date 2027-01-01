# Stage 2.1 (Better Data Collection): final staging verification

| | |
|---|---|
| Project | AEGIS: Multi-Tenant AI Incident Investigation and Reliability Platform |
| Status | **Passed staging validation**, 27 December 2026. Not a production approval. |
| Approved commit | `797153cc7849dc7f0c0ba69d3a72d513556bf8bb` (short: `797153c`) |

This is the baseline for later work. The commit that adds this file changes documentation only; the code that was tested is `797153c`.

## A. Executive summary

- **Implemented:** AEGIS receives logs, metrics and traces continuously over OpenTelemetry, keeps them separate for each company, and shows them on a Telemetry page. Before, it had only pasted text, an alert webhook and a local collector script.
- **Validated:** 110 of 110 checks passed against staging: 70 in a browser on the protected Vercel Preview, 40 directly against the staging API.
- **Incomplete:** the points in section G, one known fault in the recovery check (section E), and the main staging address, which still shows the previous version.
- **Not part of this stage:** investigations do not use this telemetry yet. That is Stage 2.2.

## B. Implementation summary

How it works, all limits and the way back are in [TELEMETRY.md](../TELEMETRY.md).

| Part | What was built |
|---|---|
| OpenTelemetry intake | `POST /api/otlp/v1/logs`, `/metrics` and `/traces`; protobuf or JSON, gzip allowed. Prometheus metrics come through the OpenTelemetry Collector |
| Logs, metrics, traces | One common form for each record, next to the original, which a database trigger protects from changes. Trace ids connect logs and spans. Known patterns of secrets are replaced before storage |
| Connection keys | One key for each sender. The key alone decides the company, the environment and the kind of data. Only its SHA-256 hash is stored, and the key is shown once |
| Creating, replacing, revoking | Owners and admins only, written to the audit log. A replaced or revoked key stops at once |
| Tenant isolation | Every query is limited to one company, and foreign keys tie the side tables to the company of their connection. A company id sent by a client is never trusted. PostgreSQL row-level security is not used |
| Storage and request limits | 100,000 records and 100 MB for each company, 400 MB for all together, counted exactly by database triggers; size, rate and concurrency limits for requests |
| Retention and clean-up | 7 days. A task of its own runs after the start, every 6 hours and while data arrives. A full company first loses its expired records |
| Telemetry page | Health, logs, metrics, traces and connections, with filters, original records and a visible label for synthetic data |
| Synthetic test shop | Four services with a Collector and Jaeger, in [`lab/`](../../lab/README.md) |
| Migration `008_telemetry.sql` | The telemetry tables |
| Migration `009_telemetry_limits.sql` | Exact storage counting, record sizes, key change date, company foreign keys |

Both migrations change telemetry tables only. Seven faults found before the deployment, and their fixes, are in the [execution tracker](../40_HOUR_EXECUTION_TRACKER.md#faults-found-before-deployment).

## C. Deployment record

| Item | Record |
|---|---|
| Branches | Developed on `claude/inspiring-bell-fq1dtu`; `staging` was at the same commit, `797153c` |
| Render staging | Service `aegis-api-staging`, <https://aegis-api-staging.onrender.com>, started by hand, live on 27 December 2026 at 08:32 UTC. Automatic deployment is off, one instance, free plan. The commit before was `3f8cfd8` |
| Neon staging | Migrations 008 and 009 are in `schema_migrations` (nine rows), confirmed by the project owner in the Neon console. The owner also confirmed a backup before the deployment |
| Vercel staging | Project `aegis-staging`, a **Preview** deployment of `797153c`, created on 27 December 2026 at 09:09 UTC |
| Production | `main` stayed at `adb2a264144eee50f14837e9479bff6fcacce98f`. The live Render service and the live Vercel project's settings and live address were not changed |

**Two different frontend addresses. Do not mix them up:**

| Address | Shows |
|---|---|
| Preview: <https://aegis-staging-49dtqrqwy-model-maker.vercel.app> | **The validated version, `797153c`.** Protected: needs a Vercel login with access to the project |
| Main staging address: <https://aegis-staging-puce.vercel.app> | **The previous version, `6d612da`**, without the Telemetry page. Not part of this validation |

**Preview-only build guard.** The Build Command of `aegis-staging` starts a build only if all three are true: the environment is `preview`, the commit is exactly `797153c`, and `BACKEND_URL` is exactly the staging API. Therefore:

- the Preview is known to use the staging API, because the address is fixed at build time;
- any other commit, and any build for the main staging address, fails on purpose until the guard is changed with approval.

## D. Final test results

| Test area | Result |
|---|---:|
| Sign-in and authentication | 22/22 |
| Companies, roles and invitations | 20/20 |
| Telemetry pages | 19/19 |
| Real telemetry ingestion | 23/23 |
| Stage 1 demonstrations | 9/9 |
| Tenant isolation, cleanup, approvals and recovery | 17/17 |
| **Total** | **110/110** |

- **Real telemetry ingestion** is `lab/check.py`: 25 synthetic orders through four services, read back from AEGIS and compared with Jaeger. "Real" means real OpenTelemetry traffic, not real customers. It went through a small relay on the test machine straight to the staging API, not through the website.
- **The last 17:** 6 for company separation, clean-up state and Gemini being off; 6 for approval rules; 3 for recovery; 2 for revoking a key.
- **Corrected test script:** in the first run, three recovery checks were reported as failed. The script read the wrong field of the answer; AEGIS had answered correctly. The script was corrected and all three passed. AEGIS itself was not changed.
- **During the tests:** no server errors, crashes or restarts in the Render logs, no Vercel runtime errors, and about 106 MB of 512 MB memory in use.
- **On a development machine, same commit:** 690 of 690 backend tests on PostgreSQL 16; 689 of 690 on 18.7 (section G, point 5).

The browser scripts were temporary and are not in the repository.

## E. Stage 1 regression results

Staging has no Gemini key, so all diagnoses came from the offline rules.

| Demonstration | Result |
|---|---|
| Healthy system | "No fault found in this data"; nothing to approve |
| Cause and downstream victim | `paymentservice` named as the cause, `checkoutservice` as a likely victim; the same in both runs |
| Human-approved dry run | Approval is refused before a person confirms the diagnosis. The approved proposal is text only, and AEGIS says that nothing was executed |

**Known fault: recovery check with normal response times.** The rule says "recovered" only if the response time falls to half or less, even if it was never high. In the dry-run demonstration the errors went from 2 to 0 and the response time stayed normal (40 ms before, 45 ms after), but the verdict was `not-recovered`. The rule is `compare_recovery` in `backend/app/core.py`, with a twin in `lib/recovery.ts`. It is older than Stage 2.1, and `main` has it too.

With an incident whose response time was really high (2,900 ms), the three verdicts `recovered`, `not-recovered` and `inconclusive` were correct.

## F. Security and clean-up

| Item | State after the tests |
|---|---|
| Temporary Vercel access link | Revoked. The old link and the saved visitor cookie lead to the Vercel login |
| Preview protection | Active; Vercel lists no active access link |
| Synthetic test shop | Stopped |
| Its telemetry key | Revoked; AEGIS answers 401 |
| Test records | **Kept on purpose:** companies "Stage21 Test Demo Shop", "Stage21 Test Foods", "Stage21 Test Rides" and "Stage21 Test Pay"; four "Stage21" accounts; two incidents, two unanswered invitations and synthetic telemetry |
| Production, `main`, live Vercel project | Unchanged |

This file contains no passwords, keys, database addresses or access links.

## G. Known limitations and unverified items

1. **Render to Neon:** which Neon branch the staging API uses was not independently verified, because the value of `DATABASE_URL` was not looked at. Indirect evidence: migrations 008 and 009 appeared in the staging database, and only this API had been deployed with them.
2. **Expired records:** their deletion was not verified on staging, because nothing there was old enough. The clean-up task ran without error. The deletion itself is proven only by local tests.
3. **Storage and request limits:** proven locally, not under load on staging.
4. **Gemini:** diagnoses with Gemini were not tested; staging has no Gemini API key.
5. **PostgreSQL 18.7:** `test_connections_are_reused` fails (689 of 690 pass). Details: [STAGING_ACCEPTANCE.md](../STAGING_ACCEPTANCE.md).
6. **Many users at once and other browsers:** not tested. Only Chromium was used.
7. **Public API documentation:** `/docs`, `/redoc` and `/openapi.json` can be read without a login.
8. **Main staging address:** still the previous version (section C).

Also not covered on staging: removing a member (passed locally), and real company traffic. The free Render plan sleeps when idle, so the first request can take over a minute.

## H. Remaining work before production

Nothing here is approved or started. Each point needs its own decision.

- [ ] Confirm in the Render and Neon consoles that the staging API uses the staging branch, without copying the address anywhere (G1)
- [ ] After the 7 days, check on staging that expired records are gone (G2)
- [ ] Test storage and request limits on staging with an agreed load (G3)
- [ ] Decide on a Gemini key for staging, then test diagnoses with Gemini (G4)
- [ ] Decide on `test_connections_are_reused`: correct the test or the pool (G5)
- [ ] Test with many users at once, and in Firefox, Safari and Edge (G6)
- [ ] Decide whether `/docs`, `/redoc` and `/openapi.json` stay public (G7)
- [ ] Change the build guard and bring the main staging address to the approved version (G8)
- [ ] Correct the recovery rule for normal response times, in Python and TypeScript (section E)
- [ ] Solve two API servers starting migrations at the same time ([STAGING_ACCEPTANCE.md](../STAGING_ACCEPTANCE.md)) before using more than one instance
- [ ] Decide on a server plan that does not sleep
- [ ] Decide what happens to the Stage21 test records

## I. Stage 2.2 readiness

Stage 2.1 gives Stage 2.2 (Investigation Intelligence) its data: logs, metrics and traces of one company, with one common form, service names, UTC times, trace ids that connect logs and spans, and the original of every record as evidence.

Stage 2.2 starts from these facts:

- Investigations still read only incident evidence (`telemetry_items`), not `telemetry_records`.
- All telemetry on staging is synthetic and is labelled so. It says nothing about accuracy on real systems.
- Telemetry is deleted after 7 days. An investigation that must keep its evidence needs its own copy.
- Company separation is done by the server's queries. Every new query must keep it.

**Stage 2.2 has not been started.** It needs its own approval.
