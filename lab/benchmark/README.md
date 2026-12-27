# Investigation benchmark

Checks whether AEGIS finds the right cause for faults whose cause is known. Everything here is **synthetic**. Results say nothing about accuracy on real systems. Rules and scoring: [design, section 10](../../docs/STAGE_2_2_DESIGN.md#10-benchmark).

| File | What |
|---|---|
| `scenarios.json` | The ten known scenarios with expected answers and their live runs (30 in total) |
| `scenario.py` | Checks a scenario file and works out the expected answer from the injected fault |
| `render.py` | Turns a scenario into logs, metrics and traces |
| `seal.py` | Seals the unseen variants |
| `unseen-checksums.json` | SHA-256 checksums of the sealed variants. The variants themselves are not in the repository |
| `test_benchmark.py` | Tests: `python -m pytest lab/benchmark` |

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
