# Investigation benchmark

Checks whether AEGIS finds the right cause for faults whose cause is known. Everything here is **synthetic**. Results say nothing about accuracy on real systems. Rules and scoring: [design, section 10](../../docs/STAGE_2_2_DESIGN.md#10-benchmark).

| File | What |
|---|---|
| `scenarios.json` | The ten known scenarios with expected answers and their live runs (30 in total) |
| `scenario.py` | Checks a scenario file and works out the expected answer from the injected fault |
| `render.py` | Turns a scenario into logs, metrics and traces |
| `seal.py` | Seals the unseen variants |
| `regressions.json` | Two generated scenarios that once showed a fault in AEGIS. Regression tests, not part of the benchmark |
| `results/` | Raw results of the official runs |
| `unseen-checksums.json` | SHA-256 checksums of the sealed variants. The variants themselves are not in the repository |
| `score.py` | The eight checks of one answer, each on its own |
| `proof.py` | Counts everything in a saved snapshot again, from the raw records and without any code of AEGIS |
| `opinion.py`, `test_opinion.py` | Gemini, the rules and two simple baselines on the same faults |
| `live.py`, `unseen.py`, `aegis.py` | Run the 30 live runs, and the unseen variants once |
| `test_benchmark.py`, `test_score.py` | Tests: `python -m pytest lab/benchmark` |

## The known scenarios

| ID | Scenario | Injected | Expected answer | Direct impact | Indirect impact | Live runs |
|---|---|---|---|---|---|---|
| S01 | Healthy system | nothing | No fault found | none | none | 3 |
| S02 | High latency | `order-service` 600 ms slower | `order-service`, slow | `api-gateway` | none | 3 |
| S03 | Higher error rate | `payment-service` fails 30% | `payment-service`, errors | `order-service` | `api-gateway` | 3 |
| S04 | Failed dependency | `payment-service` stopped | `payment-service`, not reachable | `order-service` | `api-gateway` | 3 |
| S05 | Database failure | database paused | database, not reachable | `inventory-service` | `order-service`, `api-gateway` | 3 |
| S06a | CPU anomaly, slow requests | `payment-service` calculates | `payment-service`, CPU | `order-service` | `api-gateway` | 2 |
| S06b | Memory anomaly, requests normal | `order-service` memory 90% | Anomaly observed, cause `Insufficient evidence` | none | none | 1 |
| S07 | Cascading failure | `payment-service` 5.5 s slower, callers run into time limits | `payment-service`, slow | `order-service` | `api-gateway` | 3 |
| S08 | Two unrelated problems | `payment-service` fails 50%; stock question 600 ms slower | two problems, kept apart | `order-service`; `api-gateway` | `api-gateway`; none | 3 |
| S09 | Too little data | a third of very few requests fails | `Insufficient evidence` | none | none | 3 |
| S10 | Recovery | `payment-service` fails 80% for 120 s, then normal for 600 s | `payment-service`, errors; recovery after 120 s | `order-service` | `api-gateway` | 3 |

In a live run, the measured times in `lab/truth.jsonl` replace the planned ones. `db:postgresql` is the name of the database in the files.

## Live runs

```bash
python lab/benchmark/live.py --api http://localhost:8000 --db <database url> --out live.jsonl
```

- AEGIS takes the normal values from the 25 minutes before an incident. No other fault may lie in there. **One shop would need over 13 hours**, so ten complete shops run side by side, each with its own company in AEGIS and three different scenarios. This takes about 1 hour and 45 minutes.
- The reporter enters the measured start and end of the fault. AEGIS learns nothing else.
- The same data is investigated twice. The snapshot is then counted again from the raw records by `proof.py`.
- Every started run counts. Only a failed setup may be repeated (`--only S03-2`), and the report says so.
- The storage limits per company are raised for this (`AEGIS_TELEMETRY_MAX_RECORDS`, `_MAX_MB`, `_TOTAL_MB`): three runs in one company are more than the normal limit of 100,000 records.
- Two reading intervals are 20 seconds in the shop, and 30 seconds in rendered data.

### Frozen before the first official run, 27 December 2026

| What | Value |
|---|---|
| Engine | `2.2-scoring-1+timeline-1` |
| SHA-256 of the scoring numbers | `109979ac609f74f0b49c1b5589d544d6bee7313696e48ded1234b82ad21e3c68` |
| SHA-256 of all settings in a snapshot | `bc441c805ce030b3700f1e7c44e14b6562627e9614c1f5d6d5450b2acb0e1bac` |
| SHA-256 of the numbers for related incidents | `f1fcbf218e58b371efd6cc58cb173d9c9e149103cc3d34671a265cca42050853` |
| Application code | Unchanged since `266258b` (Step 6) |

**Known before the official runs.** The runner was rehearsed with S03, S05, S06a and S08 and only 90 seconds of normal work. S06a and S08 cannot be found without normal values. S05 showed a real gap: AEGIS named the right database, but as "errors" and not as "not reachable", because the shop reports a paused database mostly as `couldn't get a connection after 2.00 sec`. The rendered data has another message. The engine was **not** adapted.

## The unseen variants

They show whether the rules also work for faults that nobody tuned them for. Order:

1. Seal the variants and commit `unseen-checksums.json`, before any scoring code exists.
2. Develop the rules with the known scenarios only.
3. Freeze the rules, then open the sealed file **once**. A file whose checksum does not fit is not used.

**Status when the scoring (Step 3) began, 27 December 2026:** no teammate has sent variants. The 20 variants made by Claude's generator are the only unseen set, and they are **not independent**. Their checksums were committed in `be4b080`, before any scoring code existed. The sealed file is with the project owner and was not opened. Teammates can still add variants until the rules are frozen in Step 7; for these, the checksums come after the first scoring code, and the report must say so.

`"independent": false` means that Claude wrote the generator and knows its possible range, but not the drawn values. Such results are always reported apart from independent ones.

| Drawn at random | Range of the generator |
|---|---|
| Services | Other names, 1 or 2 routes, up to 3 levels below the entry, other databases |
| Requests | One every 1 to 4 seconds; for "too little data" fewer than 8 in total |
| Time | Incident of 4 to 10 minutes; with recovery 12 to 20 minutes |
| Strength | 250 to 2,000 ms slower, 15% to 100% failures, CPU 0.45 to 2 cores, memory 88% to 98% |
| Noise | Client errors up to 10%, slow requests up to 2%, harmless warnings up to 10% |
| Gaps | Logs, metrics or traces of up to 2 services missing, for the affected service only briefly |

At least 12 requests are hit by every fault, so that there is something to find.

## Guide for a teammate who writes variants

Please do not look at the scoring rules or at results, and do not show your files to anyone.

1. Copy one scenario from `scenarios.json` into a new file, for example `my-variants/one.json`, outside this repository. Remove the part `live`.
2. Change services, times, strength, noise or gaps. Give it a new `id`. Set `based_on` to the number of the scenario it resembles (1 to 10).
3. Check it. The script explains each mistake and prints the expected answer that belongs to your faults:

```bash
python lab/benchmark/scenario.py my-variants/one.json
```

4. When all are ready (20 are ideal, every single one helps), seal them:

```bash
python lab/benchmark/seal.py --pack my-variants/*.json --author independent --out unseen-variants.sealed
```

5. Send only the changed file `unseen-checksums.json`. Keep your files and the sealed file until you are asked for them.

| Field | Meaning |
|---|---|
| `before_s`, `incident_s` | Seconds of normal work before, and length of the incident. Second 0 is its start |
| `routes` | Address, one request every `every_s` seconds, and who calls whom. A database is written `db:mysql` and stands at the end |
| `own_ms` | Normal time of each service and database, without the ones it calls |
| `faults` | `slow` (`extra_ms`), `errors`, `down`, `cpu` (`level` in cores), `memory` (`level` from 0 to 1); `share` is the part of the requests that is hit |
| `noise` | Shares of client errors, slow requests and harmless warnings |
| `gaps` | `logs`, `metrics` or `traces` of a service that never arrived |
| `enough_data` | `false` only if there are too few requests to name a cause |

## Second opinion of Gemini, and the baselines

`opinion.py` sends the same synthetic faults to all four methods and compares their answers with the known truth. Gemini gets only what the [second opinion](../../docs/GEMINI_SECOND_OPINION.md) sends.

| Method | What it does |
|---|---|
| Fixed rules of AEGIS | The normal investigation |
| Gemini, second opinion | One question about each investigation, without the answer of the rules |
| Most error lines | Blames the service with the most error lines in its log |
| Worst numbers | Blames the service with the most failed requests or the largest slowdown |

AEGIS must run on your own computer, never staging or production, with more room for telemetry:

```bash
AEGIS_REQUIRE_AUTH=1 AEGIS_TELEMETRY_MAX_RECORDS=1000000 AEGIS_TELEMETRY_MAX_MB=2000 AEGIS_TELEMETRY_TOTAL_MB=4000 AEGIS_SNAPSHOT_MAX_MB=8 AEGIS_SNAPSHOT_TOTAL_MB=100 DATABASE_URL=$TEST_DB python -m uvicorn app.main:app --app-dir backend --port 8010
```

```bash
python lab/benchmark/opinion.py --api http://localhost:8010 --out gemini-1.jsonl --fresh 20 --price-in 0.30 --price-out 2.50
```

This asks Gemini 31 times: the 11 known scenarios and 20 new random ones. The key is read by AEGIS from `.env`, not by this program. After three questions in a row without an answer it stops and says INCOMPLETE. The prices are Google's for `gemini-3.5-flash-lite` as noted in `backend/app/known_benchmark.py`; check them first. On a free key nothing is charged. `--without-gemini` needs no key, and `--seed` repeats the random faults of an earlier run.

### Results without Gemini (28 December 2026)

The 11 known scenarios and 100 new random ones, seed `10414523267593`, all counted, none left out. Raw results: `results/baselines-2026-12-28.jsonl`.

| Method | Right service, of 84 faults | Also the right kind of failure | Named a wrong service | Cause named although there is none, of 27 |
|---|---|---|---|---|
| Fixed rules of AEGIS | **84** | **84** | 0 | 0 |
| Most error lines | 6 | names none | 35 | 3 |
| Worst numbers | 22 | names none | 54 | 0 |

**How to read this.** The generator was written by Claude, who also wrote the rules, so the set is **not independent**, and generated data is cleaner than a real system. In the live test shop the same rules were right in 20 of 23 runs. The table shows that guessing from error lines or from the worst numbers mostly blames a victim. It does not show how good AEGIS is on real systems. Two separate problems at once count as right only when both are named; the baselines can name only one.

### Results with Gemini

**Not measured yet.** Nobody has run it with a real key.

## Results of the 30 official live runs (27 December 2026)

Synthetic faults in the live test shop, frozen engine, recorded before the unseen variants were opened. Raw results: `results/live-2026-12-27.jsonl`. No run was repeated or left out.

| Check | Passed | Not passed |
|---|---|---|
| Root cause | 20 of 23 | S05-1, S05-2, S05-3 |
| Direct impact | 20 of 23 | S05-1, S05-2, S05-3 |
| Indirect impact | 20 of 23 | S05-1, S05-2, S05-3 |
| Evidence | 30 of 30 | none |
| False positives | 30 of 30 | none |
| Observed signals | 24 of 24 | none |
| Recovery | 3 of 3 | none |
| Repeatability | 30 of 30 | none |

S05: AEGIS named the right database, but as "errors" with low confidence and not as "not reachable". The impact checks need the right cause, so they do not pass either.

## Results of the 20 unseen variants (27 December 2026)

**Generated by Claude, not independent.** Opened once, after the 30 live results were committed, with the checksum confirmed and the engine unchanged. Raw results: `results/unseen-2026-12-27.jsonl`.

16 of 20 investigations completed and passed every check that applies. 4 ended with a server error and count as not passed. The table that `unseen.py` prints leaves such runs out; this one does not:

| Check | Passed |
|---|---|
| Root cause | 10 of 14 |
| Direct impact | 10 of 14 |
| Indirect impact | 10 of 14 |
| Evidence | 16 of 20 |
| False positives | 16 of 20 |
| Observed signals | 12 of 16 |
| Recovery | 2 of 2 |
| Repeatability | 16 of 20 |

The four: two of type 4, one of type 5, one of type 8.

## Changes after the official runs

The official results above stay as they are. The following came later, so these 20 variants can no longer count as unseen for the changed version.

| Change | Why | Scoring numbers |
|---|---|---|
| `73892e9`: a database that went quiet cites the calls before | The four server errors. A stopped service left a database without calls, and AEGIS had no evidence for "not known" | Unchanged |
| `5bd6786`, engine `grouping-2`: a common entry service no longer joins two separate problems | Found with 72 further random scenarios: 2 of 15 with two problems named only one | Unchanged |

S05 is unchanged and still an open defect: a paused database is named as "errors", not as "not reachable".
