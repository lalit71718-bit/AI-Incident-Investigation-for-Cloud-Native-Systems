# AEGIS Held-out Benchmark v2 — 25 December 2026

Six unseen fault scenarios (H01 to H06) for the final evaluation. **They stay sealed: AEGIS has not been run on them.**

- **Origin.** Recorded on 25 December 2026, 12:30 to 13:19 UTC, with the OpenTelemetry Demo. They are not recovered recordings, and they must not be described as original recordings of any earlier set. No earlier H01 to H06 set is known to exist.
- **Files.** 7 runs and 7 proof files. H06 was recorded twice: the first run was spoiled by a Kafka memory crash and is kept as `H06-set-aside`.
- **Contents.** Telemetry already selected and cleaned by `harness/collect.mjs`, not a full export of Prometheus, Jaeger or the logs.
- **Seal.** `heldout-v2.sha256` (14 files) and `heldout-v2-definition.sha256` (2 files). The first list was written at 13:10 and once more at 13:19, to add the repeated H06.
- **Where they are.** Outside this repository, because they contain the answers. Never copy them into `data/incidents`: everything there is imported into the AEGIS database.

Check the seal from the folder that holds `runs/` and `proof/`:

```bash
sha256sum -c heldout-v2.sha256
```

## Known faults

`known-runs.sha256` lists the 13 runs and proof files of Step 1 (outside this repository, like the held-out set). `original-runs.sha256` lists the ten original runs, the rejected ones, the fault definitions and the published results as they were in commit `99848a2`; a backend test checks it. The scorer refuses to run when a file differs.
