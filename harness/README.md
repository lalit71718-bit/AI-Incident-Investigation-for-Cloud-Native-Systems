# Fault harness

Reproducible fault injection on the OpenTelemetry Demo (Online Boutique-style microservices), with a collector that writes
bounded incident files the workbench can investigate. Plain Node 18+, no dependencies.

## One-time setup (Windows, PowerShell)

1. Docker Desktop installed and running. This PC has about 7.7 GB RAM: use the **minimal** demo below, close other heavy apps, and expect F10 (Kafka) to need the full demo.
2. Clone the demo next to this repo (it is a separate project, not part of AEGIS):
   `git clone --depth 1 https://github.com/open-telemetry/opentelemetry-demo.git`
3. Start it (minimal = core services plus Jaeger, Prometheus, Grafana, no Kafka):
   ```powershell
   cd ..\opentelemetry-demo
   docker compose --env-file .env --env-file .env.override -f compose.yaml -f compose.observability.yaml -f compose.extras.yaml up --force-recreate --remove-orphans --detach
   ```
   The first start downloads several GB of images. Demo UI: http://localhost:8080, Jaeger: http://localhost:8080/jaeger/ui, flag UI: http://localhost:8080/feature/, Prometheus: http://localhost:9090.
4. Check the fault catalog against this demo version (flag names change between versions):
   ```powershell
   $env:DEMO_DIR = "C:\path\to\opentelemetry-demo"
   npm run harness:check-flags
   ```
   All 12 matched demo commit ac5145a on 2026-12-10 (static check only).
5. Confirm the metric `traces_span_metrics_duration_milliseconds_bucket` exists in Prometheus (http://localhost:9090) and adjust the queries in `collect.mjs` if not.

## Run one fault

```powershell
$env:DEMO_DIR = "C:\path\to\opentelemetry-demo"
npm run fault:run -- F04
```

This resets all flags, injects one fault, waits 240 s, collects the window and resets again. Output goes to `data/incidents/` (**not** ignored by git: look at new files before you commit) and appears in the workbench dropdown as `[collected]`.

## What is collected

Each file holds at most 160 items: the change event, all metrics, up to 4 different operations per service (failed ones first, with the error message), then logs (application errors before telemetry-export noise). It also holds `dependencies`: who called whom, with failed calls. Until 25 December 2026 the limit was a plain cut at 90 items, which dropped the change event in all ten scored runs, so faults must be collected again to benefit.

Some demo services write in their error text that a feature flag caused the failure. The collector withholds such messages, because they would give the answer away.

## Safety and honesty

- Targets only your own local demo (`DEMO_DIR`). Do not point `DEMO_DIR` at anything shared.
- The collector adds only a neutral change event ("Feature flag configuration changed"); the fault name and the ground truth never reach the analyzer or the browser.
- `groundTruth` in each file is for scoring only.

## Status

`npm run harness:test` checks the catalog and the transform without Docker. The inject/reset logic was tested against a fake flag file, and the whole path (inject, collect from Prometheus, Jaeger and docker logs, reset) has been run live **for F04 only**. The other 11 faults have not been run; F10 needs the full demo. See "Lessons from the first live run" below.

## Evaluation

In the workbench, **Run Evaluation** (or `POST /api/evaluate`) scores every collected incident that has ground truth, using the same redacted telemetry for both systems:

- **AEGIS**: the investigation pipeline with the citation verifier.
- **Baseline**: one raw-log Gemini prompt (`lib/baseline.ts`), no tools, ids or verifier. Needs `GEMINI_API_KEY`.
- Metrics: top-1 and top-3 service accuracy, median latency, tokens (real API usage), and cost only if `GEMINI_PRICE_IN_PER_M` / `GEMINI_PRICE_OUT_PER_M` are set. Baseline failures count as misses.
- Output: `data/results.json`; the landing page reads it, so numbers appear only after a real run.
- Tested so far with the unit tests in `harness/score-test.mjs` and a throwaway offline run; no real fault runs or Gemini comparison yet.

## Lessons from the first live run (small PC)

- Jaeger 2.x has no `/api/services` or `/api/traces`; `collect.mjs` uses `/jaeger/ui/api/v3/...` and falls back to v1 for older versions.
- With 7.7 GB RAM and Docker capped at 5 GB, `product-catalog` and `checkout` were OOM-killed at the demo's 20 MB limits. A local, untracked override `compose.local-override.yaml` (80 MB for those two) fixed it; pass it as an extra `-f`.
- Under load Jaeger can return 504; the collector retries and records any remaining gap in the incident `note`.
- Use `--wait 420 --minutes 7` on slow machines; check that the faulty service actually appears in the collected items before trusting a run.

## Safety and run quality

- **Local targets only.** `collect.mjs` refuses any metrics or trace address that is not `localhost`, `127.0.0.1` or `::1`. Override with `AEGIS_ALLOW_REMOTE_TARGET=1` only for a system your team owns.
- **Provenance.** Every collected incident carries a `provenance` block (origin, collector, demo commit, time, platform, `containsClientData: false`). The backend stores it with the incident.
- **Run quality check.** `npm run harness:check-runs` reports, per collected incident, whether the telemetry shows any sign of trouble on the true root-cause service. A run that shows none probably never triggered the fault. Re-run it, and if it is set aside, record why. It is a quality check, not a score.

## Lessons from the full run (2026-12-11)

- On a PC this size, a stuck Docker engine made the collector's `docker_stats` receiver fail at start-up, so the collector restarted in a loop and dropped telemetry. Removing that receiver from the demo's `otelcol-config-extras.yml` fixed it. Check `docker inspect otel-collector` restart count before a run.
- Stop what you do not need (OpenSearch, Grafana, flagd-ui, astronomy-db) to free memory; Prometheus stalled when the host had under 150 MB free.
- Run `npm run harness:check-runs` after every run. `harness/run-batch.ps1 F01 F02 ...` runs several faults in a row.
- The collector gathers latency, error rate, spans and logs, not memory or CPU, so resource-exhaustion faults that show up only in memory (F03) are not observable.
