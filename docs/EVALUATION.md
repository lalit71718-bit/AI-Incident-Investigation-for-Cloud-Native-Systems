# Evaluation method

> **WITHDRAWN (13 December 2026): do not quote the real-fault accuracy figures below.** The test setup had broken the `product-catalog` service in most runs, so they measure that setup, not AEGIS. **Current result (13 December): AEGIS top-3 3 of 10, top-1 1 of 10; see [eval-live-round2.md](results/eval-live-round2.md).**

This page is about **pasted text**. The investigation of stored telemetry has its own [benchmark](../lab/benchmark/README.md), with the 30 live runs, two simple baselines on the same faults, and the measurement for the second opinion of Gemini.

Everything here is reproducible with the commands shown. Numbers appear only where a run produced them; otherwise the report says "not run".

## What is compared

| | AEGIS | Baseline: "raw-log prompt" |
|---|---|---|
| Input | The same redacted telemetry window of the same incident | Identical telemetry, same redaction, same model and settings |
| Prompting | Items carry ids and must be cited; context control; optional ADK agent with read-only tools | One plain-text prompt with the raw lines; asks only for up to 3 service names |
| Output | Ranked hypotheses with cited evidence | Up to 3 service names |
| Checking | Plain-code citation verifier | None |

Why this baseline: pasting logs into a chat model is what an engineer under pressure actually does, so it is the cheapest honest comparison. It is **not** the only possible baseline: a rule-based correlation baseline exists in code (the offline analyzer) but is not part of the comparison table, and no manual-investigation timing was collected.

### Specific limitation of the baseline (testable)

The baseline returns **service names only**: no line, metric or trace is attached to its answer, so a reader cannot check it against the telemetry, and a wrong answer looks the same as a right one. The test is the citation columns of the report: for AEGIS every claim carries references and the verifier counts how many exist and match; for the baseline the same count is "not applicable (no citations)". The baseline's second limitation is that it has no context control: it sends every line, so its cost grows with telemetry (see the scaling measurement).

## Metrics (defined before any real run)

- **Top-1 / Top-3**: the injected root-cause service is the first / among the first three distinct services returned (names normalised, `paymentservice` = `payment`). Misses, failures and no-data runs count against the system.
- **Time to diagnosis**: wall-clock latency of one investigation. Manual-investigation time is not measured.
- **Tokens and cost per incident**: real token counts reported by Gemini. Cost is computed only if `GEMINI_PRICE_IN_PER_M` / `GEMINI_PRICE_OUT_PER_M` are set; no price is assumed.
- **Citation validity**: cited evidence references that exist in the telemetry **and** belong to the cited service, divided by all references; also the share of hypotheses whose citations all verify. It is an existence check. It does not prove that an item supports the claim.
- **Failures and retries**: model-call failures (fallback to offline rules) and retry counts per run.

### Targets (stated up front; they are targets, not results)

On at least 10 collected faults: AEGIS top-3 ≥ 75% and top-1 not worse than the baseline; citation validity ≥ 95%; median time to diagnosis ≤ 60 s; no run that silently drops a failure. Missing the targets will be reported as missed.

## Handling missing data and failures

- No telemetry collected: no model call is made, mode is `no-data`, the run counts as a miss.
- Partial telemetry (for example no traces): disclosed in the result note and in the prompt; the run proceeds.
- Gemini 429/5xx: up to 4 attempts, `Retry-After` honoured, exponential backoff; if it still fails the offline rule-based result is shown, labelled "offline", and the evaluation counts the run as a failure of the model path.
- Baseline errors are recorded per scenario and count as misses.
- Every catalogued fault is listed; faults with no collected run appear under "Not evaluated".

## How to run

```powershell
docker compose up -d db
npm run backend:eval -- --fixtures --md docs/results/eval-fixtures-smoke.md   # synthetic smoke test
npm run backend:eval                                                          # collected incidents only (after the harness has run)
npm run backend:scaling -- --sizes 15,150,1500 --live                          # cost vs telemetry size
```

## Which model really answered

Google can answer a request with another model than the one asked for, so every Gemini request now leaves one record: requested model, served model, `modelVersion`, `responseId`, service tier, model stage, latency, HTTP status and input, output, thinking and total tokens. The records are stored in the existing `context` field of an investigation (`geminiCalls`); there is no database migration.

- A value Google does not send is `null` and listed under `unavailable`. It is never copied from the requested name, guessed or set to zero. A total over several calls is `null` when one of them did not report the value.
- Google reports one value for the model. `servedModel` is `modelVersion` without a leading `models/`, so the two are not independent proofs.
- Thinking tokens are billed as output but are not part of `tokensOut`. The cost per incident now includes them when they are reported.
- The normal path, the optional ADK agent path and the built-in web version all record this. On the agent path the service tier can only come from the `x-gemini-service-tier` response header.

**Benchmarks** may only use `gemini-3.5-flash-lite` (`APPROVED_MODEL` in `backend/app/model_identity.py`):

1. A preflight check runs first: key present, requested model, Gemini Developer API (Vertex AI off), model reachable, then one tiny request that checks the served model and the JSON answer. If anything fails, no incident is sent.
2. Every answer is checked before the next request. If the served model differs or is not reported, the run stops, is reported as `INCOMPLETE` without accuracy figures, and is not stored.
3. `--accept-served-model <exact-name>` allows exactly that model instead. It has no settings-file equivalent, never accepts a missing name, and is printed in the report title.

```powershell
npm run backend:eval -- --preflight-only      # one tiny Gemini request, no incident
```

### Only a verified answer counts

- An answer without a model identity record, or with a missing, malformed or different served model, stops the run. The reason is written to the `INCOMPLETE` report.
- When a Gemini request fails, the offline rules still answer in the app, but in a benchmark that case is a **miss** with its reason in `aegisFailure`. Before 25 December 2026 a correct offline answer was counted as a hit, so F12 of round 2 would be judged differently today. The published results are not rewritten.

### Correct answers stay with the evaluator

- The engine receives an allowlist of observations: time window, alerts, telemetry and measured service calls (`backend/app/isolation.py`, `lib/isolation.ts`). It never sees the incident id (`run-f01-...`), title, note, provenance or `groundTruth`.
- Reports, stored results and the API show a neutral case number and whether AEGIS was right, not the correct answer and not the answer given. Older stored results are shown the same way; the records are not changed.
- `--answer-report FILE` writes the correct answers for the evaluator. The file must be outside the repository.
- The published results of the ten original faults in `docs/results`, and the confidence page that reads them, still show the true causes. They are public already.

### The known faults of Step 1

`backend/app/known_benchmark.py` covers only the 13 known runs of Step 1: 7 headline runs, 2 extra runs in their own table, 3 inconclusive runs (described, never marked right or wrong) and 1 invalid run that is not sent. The 10 original runs are not scored by it. It refuses held-out runs and has no default model: `GEMINI_MODEL` must name the approved one.

```powershell
# offline rules only, no Gemini request
python -m app.known_benchmark --bench <folder> --out result.json
# real Gemini requests, three passes; --answer-report is optional and its file must be outside the repository
python -m app.known_benchmark --bench <folder> --out result.json --gemini --free-tier-confirmed-by-owner --answer-report <file>
```

- **Three passes** show how stable the answers are. They are repeats of the same scenarios, not further scenarios.
- **Limits for the whole run:** 123 requests (preflights and retries included), $1.00 and 40 minutes. `--max-requests`, `--max-usd` and `--max-minutes` can lower them, never raise them.
- **Tier:** state exactly one, `--free-tier-confirmed-by-owner` or `--paid-tier-confirmed-by-owner`, as shown under "Plan" for the key's Google project. AEGIS cannot check this itself, and without the option nothing is sent. On the Free Tier Google may use the content sent to improve its products, and the reported cost is what the paid tier would charge. All limits hold on both.
- **Separate results** for Gemini, the offline rules and the combined system. An offline answer never counts as a Gemini answer.
- **Checksums** of the evidence are compared before and after every pass. A run that stops for any reason is marked INCOMPLETE and holds no accuracy figures.

A normal investigation in the app does not stop: an engineer still gets the answer, and the mismatch is recorded.

## Results so far (synthetic only, real Gemini, gemini-2.5-flash, 2026-12-11)

**Fixture smoke test** (`docs/results/eval-fixtures-smoke.md`): two tiny synthetic incidents. Baseline and AEGIS both ranked the true service first on both (100% / 100%); AEGIS citation validity 13/13 references, 5/5 hypotheses fully verified. This shows the pipeline works end to end. It does **not** show AEGIS is more accurate than the baseline: both fixtures are too easy and too few. No result on real collected faults exists.

**Cost vs size** (`docs/results/scaling-live.md`, padded synthetic noise, one run per size):

| Items in | Items sent | Real tokens in | Top-1 (truth paymentservice) |
|---|---|---|---|
| 15 | 14 | 891 | paymentservice (2 retries happened) |
| 150 | 120 | 7,598 | paymentservice |
| 1500 | 120 | 7,598 | checkoutservice (wrong) |

Observations, with the caveats that each size was run once and the noise is synthetic: context control caps the input at 120 items, so tokens stop growing (the whole window would have been about 52k estimated tokens at 1500 items); the cap did not make the model robust, because at 1500 items the top answer changed to a downstream service; our rough "chars / 4" estimate under-counts real tokens by about 1.8x.

## First real collected run (OpenTelemetry Demo, 2026-12-11): F04 payment failure

**Result: AEGIS missed. The true cause was not in its top 3. The raw-log baseline missed too.** One scenario out of 12; this says almost nothing about overall accuracy. Files: `docs/results/eval-live-f04.md` and `.json`.

| | Top-1 | Top-3 | Ranking returned |
|---|---|---|---|
| Truth | payment | | |
| AEGIS (gemini-2.5-flash, single prompt) | miss | miss | shipping, quote, checkout |
| Raw-log baseline | miss | miss | quote, shipping, checkout |

AEGIS citation validity on this run: 9/9 references exist and match (the citations were real, the conclusion was wrong). 4,940 tokens in, 446 out, 5.2 s, no retries or failures.

Conditions that probably made this hard (stated, not proven): the demo ran on a 7.7 GB PC with Docker capped at 5 GB, so many unrelated services showed high latency and some errors (shipping, quote, checkout, flagd, load-generator), which drowned the payment signal. `payment` had 5 of 90 items: p95 latency, error rate 0.008/s, and two `Charge [error]` spans. The fault window was 7 minutes with 5 load-generator users and the demo's checkout traffic is sparse. Nothing was tuned after seeing this result.

Run history for F04 (all on this PC): run 1 (4-minute fault, 2 users) did not show the fault in the data and was set aside; two runs failed during collection (Jaeger gateway timeout) before the collector was made retry-tolerant; run 4 produced the scored data above. These are recorded so the single scored run is not mistaken for a cherry-picked best of one.

## Ten real faults (OpenTelemetry Demo, 2026-12-11), all three systems

Files: `docs/results/eval-live-all.md` and `.json`. Model `gemini-2.5-flash`, same telemetry for all three systems, every scored fault reported.

| | Top-1 | Top-3 | Median time | Tokens in / out per incident |
|---|---|---|---|---|
| Rule-based (no model) | 0% | 10% | instant | none |
| Raw-log Gemini baseline | 10% | 10% | 5.5 s | 4,729 / 11 |
| AEGIS | 10% | 20% | 11.4 s | 5,981 / 541 |

AEGIS citation validity 127/127 references (100%) and 30/30 hypotheses fully verified; 0 model failures, 5 retries. **Target (top-3 at least 75%) not met.** Hits: F05 (rank 1 for AEGIS and the baseline), F02 (AEGIS rank 2, rule-based rank 3). Misses: F01, F04, F06, F07, F08, F09, F11, F12.

What we can and cannot conclude:
- Accuracy is low on this setup. With n=10 and one run per fault the figures are rough; a difference of one fault is 10 points, so the gap between AEGIS (20%) and the baseline (10%) is not significant.
- **Confound, not proof of cause:** in 8 of 10 runs both Gemini systems named `product-catalog` first. That service was memory-limited (our local override, to fit the PC) and is slow under load in every run, so it looks guilty whatever fault was injected. Faults with a loud local signal (F05 product-catalog itself) were found; faults whose signal is weaker than the environment's background noise were not.
- The cited evidence was real in every case (existence check only), so verification does what it is designed to do: it flags fabrication. It does not make a ranking correct.
- Setup note: the run for F03 (memory leak) was set aside, as the collector gathers no memory metrics; F10 needs the full demo. F06 and F09 had the true service present but quiet; they are kept and counted as misses. Set-aside runs and reasons: `data/incidents-rejected/README.md`.
- Not done: a no-fault control window to subtract ambient slowness. Adding it is the obvious next method change, but it must be evaluated on fresh runs, not on these.

## Where the dashboard gets its numbers

The platform dashboard (`/dashboard`) derives the accuracy confidence level by a stated rule from scored real faults: fewer than 5 scored faults means "not established", otherwise top-3 below 50% is "low", below 75% is "moderate", and at or above 75% is "meets target (small sample)". When the deployment's database holds no evaluation run, it uses the recorded results in `backend/app/platform_status.py` (`RECORDED_EVALUATIONS`). **Add a row there whenever a new real fault is scored**, so the dashboard and these results agree.

## Three systems on the same telemetry

Every scored incident goes to three analyzers: AEGIS (Gemini with bounded, redacted, verified evidence), a raw-log Gemini baseline (the same telemetry pasted into one prompt, no verification), and a rule-based correlation analyzer with no model. `python -m app.evaluate` reports top-1, top-3, citation validity (AEGIS only) and failures for all three, misses included.
