# AEGIS: evidence-backed AI incident investigation for cloud-native systems

Team **404BRAIN** · CODERED'26 · Problem Statement 02, *AI Incident Investigation for Cloud-Native Systems* (NTT DATA / Niveus)

**Live prototype:** https://aegis-incident-investigation.vercel.app (create an account on the sign-in page, then use the dashboard and the workbench)

AEGIS is an AI assistant for the first minutes of a cloud incident. It reads logs, metrics and traces, asks Gemini for the most likely root causes, **proves every claim by checking the cited evidence with plain code**, and waits for a human to confirm and approve any fix. It proposes dry-run actions only and never changes a system.

> **Honest status.** This is a hackathon prototype, not an autonomous or production-ready tool. Gemini, FastAPI, PostgreSQL and the deployment are real and tested. The accuracy evidence is still thin: on 10 real faults from the OpenTelemetry Demo, **AEGIS ranked the true cause in its top 3 only 2 times (20%)**, against a 75% target, and the baselines did no better (details in [Results](#results-so-far-read-this-before-trusting-any-number)). We report that instead of hiding it.

---

## Try it in 3 minutes

1. Open the [live site](https://aegis-incident-investigation.vercel.app) and click **Open platform**. **Create an account** (any email and a password of 10+ characters; use a password you use nowhere else), then sign in. The free API sleeps when idle, so the first request can take about a minute.
2. The **Dashboard** shows how far the platform can be trusted today: an accuracy confidence level with the rule behind it, claims checked, real faults scored (including the miss), and a rating with evidence for each area. Click **Open the workbench**.
3. Pick the sample incident *Checkout latency spike* and click **Run Investigation**. Watch the live steps: intake, bounded telemetry fetch, redaction, context control, Gemini request, evidence audit.
4. Open a hypothesis. Each claim lists evidence ids such as `l3` or `m2`; open them and see the exact log line or metric. A badge shows whether the citations were verified.
5. Click **Confirm Diagnosis** (or **Correct Diagnosis** / **Reject Hypothesis**), then **Approve Dry-Run** for the proposed action (or **Block Unsafe Action**). It is a dry run: nothing is executed anywhere.
6. Click **Check recovery** to compare the telemetry before and after, and read the **Audit log** panel: every run and decision is recorded, with the account that did it. (**Run Evaluation** is disabled on the public site because it makes many model calls; it returns an error there by design.)
7. Optional: use **Incident intake** to submit your own alert text. Do not paste real or confidential data (see the data notice on the form).

The mode label always tells you what produced a result: `GEMINI`, `GEMINI + ADK AGENT`, or `OFFLINE RULES · NO MODEL` (a transparent rule-based fallback used when Gemini is unavailable or the daily cap is reached).

---

## The problem and our approach

During an incident, engineers search logs, metrics and traces by hand while alerts keep firing. Naive "ask an LLM about the logs" tools are fast but can invent causes and cannot show where a claim came from.

| Idea | How AEGIS does it |
|---|---|
| Never trust an unsupported claim | The model must cite telemetry item ids. A plain-code verifier checks each cited id exists and matches the claim's service. Unverified claims are flagged, not hidden. |
| Control cost and context | Telemetry is capped per run: repeated lines are merged, long lines truncated, low-signal items dropped; the run reports items in vs. sent and real token counts. |
| Keep secrets out | Secrets and emails are redacted before the model and before the browser. |
| Humans decide | A server-enforced state machine: confirm / correct / reject first, then approve or block. Approving before confirming is refused by the server. |
| Be honest about failure | Missing telemetry is disclosed, no data means no model call, Gemini failures fall back to a labelled offline analysis with retries and waits reported. |

## How it works

```mermaid
flowchart LR
  A[Alerts + telemetry<br/>logs, metrics, traces] --> B[Bounded fetch<br/>+ redaction]
  B --> C[Context control<br/>merge, truncate, rank]
  C --> D[Gemini 2.5 Flash<br/>single prompt or ADK agent]
  D --> E[Evidence audit<br/>plain-code citation check]
  E --> F[Ranked hypotheses<br/>with confidence]
  F --> G{Human gate<br/>confirm / correct / reject}
  G --> H[Approve or block<br/>dry-run action only]
  H --> I[Recovery check<br/>before vs after]
  G -.-> J[(Append-only audit log)]
  H -.-> J
  D -.-> K[Offline rules fallback<br/>labelled, no model]
```

**Gemini usage**

| Where | What |
|---|---|
| `backend/app/gemini.py`, `investigate.py` | One structured-JSON prompt over redacted telemetry. Retries with back-off and `Retry-After`, bounded attempts, counted in the result. |
| `backend/app/agent.py` (set `AEGIS_AGENT=adk`) | A Google ADK agent with four **read-only** tools (`query_logs`, `query_metrics`, `query_traces`, `list_changes`), each capped at 25 items. |
| `backend/app/baseline.py` | A plain "paste the logs, ask for the cause" prompt, used only as the evaluation baseline. |

Default model: `gemini-2.5-flash`. The key lives only in server settings, never in the browser or this repository. Free-tier Gemini inputs may be used by Google to improve its products, so only synthetic or demo-app data should be sent.

**Stack:** Next.js 16 (App Router, React 19, TypeScript, Tailwind 4) · FastAPI + PostgreSQL 16 (psycopg) · Google ADK · Docker Compose · OpenTelemetry Demo with flagd fault injection · deployed on Vercel (web), Render (API) and Neon (database).

## Safety design

- **Read-only by default.** No cluster or Kubernetes credentials exist anywhere; actions are text proposals marked dry-run.
- **Approval is server-enforced** and recorded in an append-only audit table (a PostgreSQL trigger blocks updates and deletes).
- **Redaction** of secrets and emails before analysis and before display; ground-truth labels never leave the server.
- **Public-site limits** (`AEGIS_PUBLIC=1`): per-visitor and global rate limits, a daily Gemini cap that falls back to the offline analyzer, the evaluation run disabled, a request size limit. Covered by tests in `backend/tests/test_public.py`.
- **Login:** email and password accounts in PostgreSQL (salted scrypt hashes, server-side sessions in HttpOnly cookies, login throttling). Every run, decision and recovery check in the audit log carries the signed-in account. Prototype-grade: no password reset, email verification or multi-factor authentication.
- **Not provided:** protection against a determined abuser of the free public instance.

---

A step-by-step walk-through for judges (what to click and what each step shows) is in [`docs/JUDGE_GUIDE.md`](docs/JUDGE_GUIDE.md). Provenance and limits: [`docs/PROVENANCE_AND_LIMITATIONS.md`](docs/PROVENANCE_AND_LIMITATIONS.md). Our contribution versus the open-source demo: [`docs/CONTRIBUTION.md`](docs/CONTRIBUTION.md). Integration effort estimate: [`docs/INTEGRATION_EFFORT.md`](docs/INTEGRATION_EFFORT.md).

## Results so far (read this before trusting any number)

| What | Evidence | Outcome |
|---|---|---|
| Real faults from the OpenTelemetry Demo: 10 of 12 collected and scored (F01, F02, F04–F09, F11, F12), real Gemini | [`docs/results/eval-live-all.md`](docs/results/eval-live-all.md) | **AEGIS top-1 10%, top-3 20%**; raw-log Gemini baseline top-1 10%, top-3 10%; rule-based analyzer top-1 0%, top-3 10%. **Far below the 75% top-3 target.** Citation validity 127/127 (every cited item was real), so the references were sound while the conclusions mostly were not. |
| Two synthetic fixtures, real Gemini | [`docs/results/eval-fixtures-smoke.md`](docs/results/eval-fixtures-smoke.md) | Both systems ranked the true service first. This is a smoke test, **not** evidence of superiority. |
| Cost vs. input size (synthetic noise, one run per size) | [`docs/results/scaling-live.md`](docs/results/scaling-live.md) | Input is capped at 120 items so tokens stop growing; at 1500 items the top-1 was wrong. |

**10 of 12** planned fault scenarios were run and scored live (F03 was set aside because the collector cannot observe a memory leak; F10 needs the full demo). The accuracy measured is **low**, on a small sample in a noisy environment: in 8 of 10 runs both Gemini systems blamed `product-catalog`, a memory-capped service that is slow under load whatever fault is injected, so much of the miss comes from a test environment that cannot tell a fault from its constant background slowness. We did not tune on these results. Targets (top-3 ≥ 75%, citation validity ≥ 95%, median time ≤ 60 s) are stated in [`docs/EVALUATION.md`](docs/EVALUATION.md) as targets, not results, together with the method, the baseline's limits and every failed or aborted run.

## What is not done yet

- F03 (memory leak) not evaluable with the current collector, and F10 (Kafka) needs the full demo, which the dev laptop cannot hold. Accuracy is low; the next method step is a no-fault control window to subtract ambient slowness (not done, and any change must be re-tested on fresh runs, not on these).
- No practitioner feedback collected yet ([plan and questions](docs/PRACTITIONER_FEEDBACK.md)); demo video not recorded.
- Login is prototype-grade (no password reset, email verification or multi-factor); free-tier instances sleep when idle.
- The evaluation page in the UI is fed from the stored run in PostgreSQL; nothing on it is invented.

The itemised, row-by-row status of all 52 requirements, with rules for the percentages, is in [`docs/REQUIREMENTS_PROGRESS.md`](docs/REQUIREMENTS_PROGRESS.md) (about **58%** overall at the time of writing).

---

## Run it locally

Requirements: Node 20+, Docker Desktop, Python 3.12 (for the backend). The `npm run backend:*` scripts use Windows paths (`.venv\Scripts`); on macOS/Linux run the same commands from `backend/` with `.venv/bin/python`.

```bash
npm install
npm run dev                 # http://localhost:3000 (landing); /dashboard and /workbench after sign-in
```

Without a backend the app uses built-in Next.js handlers with an offline analyzer, and there is no login. For the real stack (add `AEGIS_REQUIRE_AUTH=1` to require login locally):

```bash
docker compose up -d db                                  # PostgreSQL on localhost:5433
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt   # Windows path; use backend/.venv/bin/python on macOS/Linux
npm run backend:dev                                      # FastAPI on http://localhost:8000
echo "BACKEND_URL=http://localhost:8000" > .env.development.local
```

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (git-ignored) to use Gemini; set `AEGIS_AGENT=adk` for the ADK agent.

| Command | Purpose |
|---|---|
| `npm run typecheck`, `npm run build` | type check and production build |
| `npm run workbench:test` | intake, approval gate, recovery, audit (Next.js side) |
| `npm run backend:test` | 56 backend tests against a real throwaway PostgreSQL (needs the `db` container) |
| `npm run harness:test` | fault-harness self-tests (no Docker needed) |
| `npm run backend:eval` | evaluation CLI: AEGIS vs. baseline on collected incidents |

## Reproduce the evaluation

1. Start the OpenTelemetry Demo and inject a fault with the harness: [`harness/README.md`](harness/README.md). The 12 scenarios, flags and ground truths are in [`docs/SCENARIOS.md`](docs/SCENARIOS.md); flag names are checked against the demo source with `npm run harness:check-flags`.
2. `npm run fault:run -- F04` injects, waits, collects logs/metrics/traces and resets.
3. `npm run backend:eval` scores AEGIS and the baseline; results are saved to PostgreSQL and shown in the workbench.

## Repository map

| Path | What |
|---|---|
| `app/`, `components/`, `lib/` | Next.js app: landing page, `/login`, `/dashboard` (platform confidence), `/workbench`, built-in fallback handlers |
| `backend/` | FastAPI service, Gemini and ADK integration, citation verifier, migrations, evaluation, 56 tests |
| `harness/` | fault-injection and telemetry-collection scripts for the OpenTelemetry Demo, 12-fault catalogue |
| `docs/` | [evaluation method](docs/EVALUATION.md), [scenarios](docs/SCENARIOS.md), [deployment](docs/DEPLOYMENT.md), [requirements status](docs/REQUIREMENTS_PROGRESS.md), [practitioner feedback plan](docs/PRACTITIONER_FEEDBACK.md), saved result files |
| `render.yaml`, `docker-compose.yml` | Render blueprint for the API; local PostgreSQL |

## Data provenance

Fixtures are **synthetic** and labelled so in the UI. Collected incidents come from the open-source OpenTelemetry Demo running on a team laptop; their ground-truth labels are used for scoring only and are stripped before analysis. No client or employer data is used anywhere.

## Configuration

See `.env.example`. Server-side only: `GEMINI_API_KEY`, `GEMINI_MODEL`, `AEGIS_*` settings (the backend also reads `DATABASE_URL`). Browser-visible: `NEXT_PUBLIC_REPO_URL`, optional `NEXT_PUBLIC_FEEDBACK_URL`.
