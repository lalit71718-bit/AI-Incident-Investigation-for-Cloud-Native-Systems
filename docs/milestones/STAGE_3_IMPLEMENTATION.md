# Stage 3 (Remediation and Recovery): implementation and verification

| | |
|---|---|
| Status, 28 December 2026 | **Implemented and tested on one development machine. Waiting for the owner's review.** Not pushed, not deployed |
| Branch | `stage-3-remediation`, on top of `f4e5cca` (Stage 2.2) |
| Data | Only synthetic, from the isolated test shop. Nothing here shows how it works on real systems |

How it works: [STAGE_3_REMEDIATION.md](../STAGE_3_REMEDIATION.md). Run the demo: [lab/README.md](../../lab/README.md#remediation-demo).

## Live demonstration

Four runs with the real test shop: real containers, real OpenTelemetry data, a real restart by Docker. Each began with 25 minutes of normal orders, then `payment-service` failed 60% of its requests. AEGIS was told only the time and the environment.

| Run | After the restart | Failed requests of `payment-service`, 5 minutes before → after | Result of AEGIS |
|---|---|---|---|
| 1, through the API | the fault was gone | 240 of 400 → 0 of 400 | **Recovered** ([report](../results/stage3/recovered.md)) |
| 2, through the API | the fault came back, as with a broken release | 240 of 400 → 240 of 400 | **Not recovered**, although the restart itself succeeded ([report](../results/stage3/not-recovered.md)) |
| 3, in the browser, in two parts | the fault was gone | 239 of 399 → 0 of 400 | **Recovered** |
| 4, in the browser, whole and without interruption | the fault was gone | 240 of 400 → 0 of 400 | **Recovered** |

The numbers of runs 1 and 2 were counted again from the raw records in the database; the difference is at most one request at the edge of a period.

Two runs did not go through at the first attempt, and both showed something to correct:

- Run 1: the demo script let the developer confirm the diagnosis. AEGIS refused, correctly. The script was corrected and went on with the same fault.
- Run 3: the page of the second person did not show the execution, because it did not refresh. The restart itself had worked. The page was corrected, and the script went on with the same incident. Run 4 then repeated everything.

In each API run a developer tried to approve and was refused, and the owner tried to execute without an approval and was refused.

"Partially recovered" and "Insufficient evidence" were tested with exact stored telemetry in PostgreSQL, not with the live shop.

![Recovery check in the Workbench](../screenshots/08-remediation-recovered.png)

## Requirements

| Feature | Status |
|---|---|
| Recommendation with evidence, risk and side effects | Implemented and tested |
| List of allowed actions | Implemented and tested. **One action can be executed**; three are dry run only |
| Approval, rejection, cancellation, roles | Implemented and tested |
| Dry run | Implemented and tested |
| Execution in the isolated test shop | Implemented and tested, live |
| Audit log and history | Implemented and tested |
| Recovery check, four results | Implemented and tested; two of the four also live |
| Final report, Markdown and JSON | Implemented and tested |
| Section in the Workbench, desktop and phone | Implemented and tested |
| Migration 012: new database, upgrade from Stage 2.2, removal | Implemented and tested on PostgreSQL 16 |

## Tests

| Test | Result |
|---|---|
| All backend tests, each file with its own database | 1080 passed, 0 failed, 0 skipped. 81 of them are new |
| Browser checks, desktop and phone | 106 of 106. 25 are new. The part for full evidence storage (Stage 2.2) was not run |
| Logic of the pages (Node) | all passed. 6 are new |
| Stage 2.2 end to end | 44 of 44 |
| Tests of the benchmark tools | 84 passed |
| Type check, production build, secret scan | passed |

No file of the Stage 2.2 engine, benchmark, test shop or older migrations was changed. The benchmark was not run again.

Security and company tests: another company sees "not found" for every address, also with a foreign request under its own incident; each role is tested; each step of the approval is tested as missing; four executions at once restart once; the agent refuses every operation, service or text that is not on its list; the database refuses an execution without an approval even without the program.

## Corrected during the work

| Found by | Problem | Correction |
|---|---|---|
| Baseline test run | Test files shared one database and disturbed each other: 33 failures and 27 errors on the unchanged Stage 2.2 code, in one process | Every test file has its own database. No application error |
| Live shop | A service that writes only errors is silent when it is well. This counted as missing telemetry | Silence counts only against the number of lines to be expected from normal times |
| Reading the first live report | A simulation and a real execution had unclear labels, and "before" had two meanings | Clear labels and "in normal times" |
| Live run in the browser | The page of a second person stayed on an old state | It refreshes by itself while a decision is open |
| Phone screenshot | The figures before and after the action were outside the screen | They stand below each other |
| Own review | Two executions at nearly the same time in one environment could both pass the rule "watched to its end" | Checked again under a lock, with a test |
| Own review | Refused attempts for lack of rights were not in the audit log | They are now, except those of auditors |

## Known limits

- **One action, one place.** Only the restart, only in the test shop, only for one company and environment per server. The other actions would need a safe connection that does not exist.
- **Same service, same fault in all live runs:** errors in `payment-service`. Slow, CPU, memory and stopped services were tested with stored telemetry or fixed rules only.
- **A paused database** is still not recognised as "not reachable" (S05, known from Stage 2.2). For databases AEGIS executes nothing.
- A recovery is judged over 5 minutes. A later relapse is not noticed; the check can be repeated, but it always looks at the same 5 minutes.
- The result shows that the trouble ended after the action, not that it ended because of it.
- One person may request and approve. The report says so; a rule for two people is a decision for the owner.
- An auditor's refused attempts are not in the audit log, as before in AEGIS.
- An older browser check ("the second person is refused…", Stage 2.2) failed once in 7 runs. It reads the list while it is loading again. Not changed.
- The live runs used raised telemetry limits (400,000 records), because the shop ran for about two hours.

## Before a release

1. The owner accepts this stage.
2. `main` and `staging` on GitHub do not contain Stage 2.2 yet. Stage 3 builds on it.
3. Backup of the database, then migration 012 (it only adds tables).
4. Leave the four `AEGIS_DEMO_CONTROL_…` settings empty on Render. Then everything works except the execution.

## Corrections after the audit of 28 December 2026

An audit of `12cf2a9` found two defects in the result of the recovery check. The owner approved their correction. Everything above describes `12cf2a9`; this section describes `3a3ce2a`. **The stage is still not accepted.**

| | Defect | Correction |
|---|---|---|
| F1 | A service that got worse could be "Partially recovered": from 38 of 75 failed requests to 8 of 8, or from 34% to 100% when the failures were fast. With only a reachability fault before, the rule alone even gave "Recovered" for 8 of 8 failed requests | "Partially recovered" needs something that is really better. A larger share of failures than before is "Not recovered". Few requests of which some failed are "Insufficient evidence". No threshold was changed |
| F2 | Every check and report said "the trouble ended after the action" | Each result has its own words. [not-recovered.md](../results/stage3/not-recovered.md) was made before the correction and is kept as it was; its first limit is wrong |

| Test of `3a3ce2a` | Result | `12cf2a9` |
|---|---|---|
| Backend, PostgreSQL 16.16 and 18.7 | 1108 passed on each, 0 failed, 0 skipped. 28 are new, none was changed or removed | 1080 on each |
| Browser | 106 of 106, twice | 105, 106, 106 of 106 |
| Browser, full evidence storage | 4 of 4 | 4 of 4 |
| Stage 2.2 end to end | 44 of 44 | 44 of 44 |
| Benchmark tools; Node tests, type check, build, secret scan | 84 passed; passed | the same |

18 of the 28 new tests fail on the old code. The others hold results that were right before.

**Live run with another fault**, made with `12cf2a9` before the correction: `payment-service` answered slowly. The slowest 5% of its requests took 2,425 ms before the restart and 5 ms after it, and AEGIS said **Recovered** ([report](../results/stage3/recovered-slow.md)). The corrected rules were not tried with the live shop.

Limits of the correction:

- A larger share of failures has no tolerance. If another signal got better while the failures rose by a hair, the result is "Not recovered", not "Partially recovered".
- Checks stored by version `3.0-verify-1` keep their result and words on the page. Their reports use the present words. A new check judges the same 5 minutes with the present rules.
- Still open from the audit: after a crash of the server, an environment stays busy until somebody opens the page (F3); an execution with a wrong confirmation name is not in the audit log (F4).

## Completion: F3, F4 and the four live results, 28 December 2026

This section describes `d744823`. The owner approved the work on F3 and F4 and the live runs. **The stage is still not accepted.**

| | Cause | Correction |
|---|---|---|
| F3 | An execution is a row with a deadline. When the server died, only `_settle` could end it, and only opening the page or the history called it. It also took the moment of the visit as the end, so the environment stayed blocked for another 5 minutes and recovery was measured at the wrong time | AEGIS looks at its start, every 15 seconds while a test shop is connected, and before every step. The deadline counts as the end. The result stays "not known", never a success, and nothing is executed again |
| F4 | Only refusals with the codes 403 and 409 were written, and only after the step had begun. Missing: wrong confirmation, invalid entries, unknown requests, too many attempts, a check too early, and all attempts of auditors | One place in `remediation_routes.py` sees every refusal of the five steps and writes person, company, time, step, reason, code and role. Foreign incidents and requests are not named |

No migration, no page and no file of Stage 2.2 was changed. 11 tests are new; no older one was changed. One of them kills a real server process in the middle of an execution. On the old code 10 of them fail; the other one holds that a refusal stays a refusal when the log cannot be written.

### Four live results with the corrected rules

Five separate test shops, each with its own containers, database, company and agent. 25 minutes of normal orders or more, then `payment-service` failed 60% of its requests. Scripts: `lab/remediation_demo.py run --scenario …`.

| After the restart | Failed requests of `payment-service`, 5 minutes before → after | Result of AEGIS |
|---|---|---|
| The fault was gone | 240 of 400 → 0 of 400 | **Recovered** ([report](../results/stage3/final/recovered.md)) |
| The fault came back with a third of the failures | 240 of 400 → 80 of 400 | **Partially recovered** ([report](../results/stage3/final/partially-recovered.md)) |
| The fault came back as it was | 240 of 400 → 240 of 400 | **Not recovered** ([report](../results/stage3/final/not-recovered.md)) |
| The collector was stopped | 240 of 400 → no telemetry | **Insufficient evidence** ([report](../results/stage3/final/insufficient-evidence.md)) |
| The fault was gone, but the server of AEGIS was killed (`kill -9`) during the restart | 240 of 400 → 0 of 400 | Execution "not known", ended by AEGIS 41 seconds after its deadline without a visitor; then **Recovered** by telemetry ([report](../results/stage3/final/server-crash.md)) |

The figures of all five were counted again from the raw records; the difference is at most one request at the edge of a period.

### Tests

| Test | Result |
|---|---|
| Backend, PostgreSQL 16.16 and 18.7 | 1119 passed on each, 0 failed, 0 skipped |
| Browser | 106, 105 and 106 of 106. The failure is the known one of Stage 2.2: the page shows the refusal and then loads the list again, and the check reads the list in between |
| Browser, full evidence storage | 4 of 4 |
| Stage 2.2 end to end | 44 of 44 |
| Benchmark tools; Node tests, type check, build, secret scan | 84 passed; passed |

### Limits that remain

- If AEGIS is away for the whole 5 minutes after a deadline, telemetry of this time can be missing. The result is then "Insufficient evidence", and it stays so.
- "A larger share of requests fails than before" has no tolerance. In the live run "Not recovered" it named `order-service` for 240 of 399 after 240 of 400. The result is right, but the raw records show no larger share: the sentence comes from one request at the edge of the period. A tolerance would be a new threshold, so it is a decision for the owner.
- Refused attempts at an incident that the company does not have are stored, but no page shows them.
- The number of refused entries has no limit. The log cannot be cleaned, so somebody with a login could fill it.
- The live faults were errors and, before the corrections, slowness. CPU, memory and stopped services were not tried live.
