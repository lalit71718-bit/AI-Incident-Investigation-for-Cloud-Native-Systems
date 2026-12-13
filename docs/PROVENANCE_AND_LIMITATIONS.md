# Data provenance and limitations

> **WITHDRAWN (13 December 2026): do not quote the real-fault accuracy figures below.** The test setup had broken the `product-catalog` service in most runs, so they measure that setup, not AEGIS. **Current result (13 December): AEGIS top-3 3 of 10, top-1 1 of 10; see [eval-live-round2.md](results/eval-live-round2.md).**

Written for the CODERED'26 PS 02 brief (requirements D2 and C). Everything here is checkable in the repository.

## Where every piece of data comes from

| Data | Source | Real or synthetic | Where it is labelled |
|---|---|---|---|
| Collected incidents (`data/incidents/run-*.json`) | The open-source OpenTelemetry Demo, run by the team on a team-owned PC. Faults are injected with the demo's own feature flags (`harness/faults.json`). | Real telemetry from a real (small, local) microservice system, with a known injected fault | Each file has a `provenance` block (origin, collector, demo commit, collection time, platform, `containsClientData: false`). In the app these incidents show source `collected`. |
| Two fixtures (checkout latency, cart restarts) | Written by the team, modelled on the Online Boutique checkout path | **Synthetic.** They prove the pipeline runs; they say nothing about accuracy. | Labelled synthetic in the workbench; excluded from accuracy numbers unless `--fixtures` is passed, and then the report says so. |
| Incidents typed or pasted into the intake form | Whoever uses the site | Unknown | Stored as `submitted`, never scored. |
| Ground truth (true root-cause service per fault) | The fault catalog, known before the run | Real | Stored apart from the telemetry. The API strips it before anything reaches the analyzer, the model or the browser. |

**No client, employer or customer data is used anywhere.** The collector reads only the team's own local demo and refuses any other host (`assertLocalTarget` in `harness/lib.mjs`, covered by `npm run harness:test`).

## What the numbers do and do not show

- **Scored real faults: 10 of 12** (see `docs/EVALUATION.md` and `docs/results/eval-live-all.md`): AEGIS top-1 10%, top-3 20%, against a 75% top-3 target; the baselines did no better. F03 was not evaluable and F10 was not run. The dashboard rates accuracy **Low**. Anything the dashboard shows beyond that comes from the live database or from the recorded results file.
- Every scored run is reported, misses and model failures included. A collected run is only set aside (`data/incidents-rejected/`) when the quality check (`npm run harness:check-runs`) shows the fault never appeared in the telemetry, and the reason is recorded in the results notes.
- Runs set aside are listed with reasons in `data/incidents-rejected/README.md`. The rule: only when the true service sent nothing or the fault's signal cannot be observed by the collector; present-but-quiet runs are kept and counted.
- Citation validity measures that a cited item exists in the telemetry and belongs to the cited service. It does **not** prove the item supports the claim.

## Known limitations

1. **Small, local, single-machine system.** The OpenTelemetry Demo on one PC with capped memory is far smaller and cleaner than a production estate. Results on it say little about large environments. Scale behaviour was measured only by a synthetic scaling test (`docs/results/scaling-live.md`).
2. **Load is light.** The demo's load generator runs 5 users, and some services are memory-limited so they stay small. Fault signals can be weaker than in real traffic.
3. **Sample size and noise.** Ten faults, one run each, one model, on a resource-starved PC where a memory-capped service is slow in every run and attracts the blame. Any percentage from this is a small-sample indication, never a performance guarantee.
4. **One model, free tier.** Gemini `gemini-2.5-flash` on a free key: rate limits (429) and brief outages (5xx) happen. Retries are bounded and a fallback to the offline rule-based analyzer is labelled as such; a fallback result is never reported as a model result.
5. **Offline analyzer is a simple correlation heuristic**, used as a fallback and as a second baseline. It is not a product feature to be proud of.
6. **Fault set is ours.** The 12 faults come from the demo's own flags. Real incidents are messier (multiple causes, unlabelled).
7. **Nothing is executed.** Remediation proposals are dry-run only, behind a mandatory human confirmation. AEGIS is a decision-support prototype, not an autonomous system and not production-ready.
8. **Login is prototype-grade:** no password reset, email verification or multi-factor authentication. Sign-up is open.
9. **No practitioner validation yet.** No SRE has reviewed the output. See `docs/PRACTITIONER_FEEDBACK.md` for the questions prepared; the answers must come from real practitioners.
10. **Free hosting.** The live API sleeps when idle (first request about a minute) and the database is a free tier. Not meant for sustained use.

## What would change these limitations

More faults run and scored, a second model for comparison, a larger demo deployment, and real practitioner review. All are listed with their status in `docs/REQUIREMENTS_PROGRESS.md`.
