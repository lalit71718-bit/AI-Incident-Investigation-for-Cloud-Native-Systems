# Fault harness

Reproducible fault injection on the OpenTelemetry Demo (Online Boutique-style microservices), with a collector that writes
bounded incident files the workbench can investigate. Plain Node 18+, no dependencies.

## One-time setup

1. Install Docker Desktop.
2. `git clone https://github.com/open-telemetry/opentelemetry-demo` and start it (`docker compose up -d`).
3. Check that every `flag` in `harness/faults.json` exists in the demo's `src/flagd/demo.flagd.json`. Flag names differ between demo versions. `inject.mjs` stops with a clear error when one is missing, so fix the catalog rather than guessing.
4. Confirm the endpoints: Prometheus (`PROM_URL`, default `http://localhost:9090`) and Jaeger (`JAEGER_URL`, default `http://localhost:8080/jaeger/ui`). Check the metric name `traces_span_metrics_duration_milliseconds_bucket` exists in your Prometheus; adjust the queries in `collect.mjs` if not.

## Run one fault

```powershell
$env:DEMO_DIR = "C:\path\to\opentelemetry-demo"
npm run fault:run -- F04
```

This resets all flags, injects one fault, waits 240 s, collects the window and resets again. Output goes to `data/incidents/` (git-ignored) and appears in the workbench dropdown as `[collected]`.

## Safety and honesty

- Targets only your own local demo. Do not point `DEMO_DIR` at anything shared.
- The collector adds only a neutral change event ("Feature flag configuration changed"); the fault name and the ground truth never reach the analyzer or the browser.
- `groundTruth` in each file is for scoring only.

## Status

`npm run harness:test` checks the catalog and the transform without Docker. The inject/reset logic was tested against a fake flag file. The Prometheus, Jaeger and docker-log queries have **not** been run against a live demo yet.

## Evaluation

In the workbench, **Run Evaluation** (or `POST /api/evaluate`) scores every collected incident that has ground truth, using the same redacted telemetry for both systems:

- **AEGIS**: the investigation pipeline with the citation verifier.
- **Baseline**: one raw-log Gemini prompt (`lib/baseline.ts`), no tools, ids or verifier. Needs `GEMINI_API_KEY`.
- Metrics: top-1 and top-3 service accuracy, median latency, tokens (real API usage), and cost only if `GEMINI_PRICE_IN_PER_M` / `GEMINI_PRICE_OUT_PER_M` are set. Baseline failures count as misses.
- Output: `data/results.json`; the landing page reads it, so numbers appear only after a real run.
- Tested so far with the unit tests in `harness/score-test.mjs` and a throwaway offline run; no real fault runs or Gemini comparison yet.
