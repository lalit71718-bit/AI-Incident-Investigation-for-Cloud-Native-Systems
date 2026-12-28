# AEGIS: evidence-backed AI incident investigation for cloud-native systems

Team **404BRAIN** · CODERED'26 · Problem Statement 02, *AI Incident Investigation for Cloud-Native Systems* (NTT DATA / Niveus)

**Live prototype:** https://aegis-incident-investigation.vercel.app (create an account on the sign-in page, then use the dashboard and the workbench)

AEGIS helps a team through a cloud incident, from the first alert to a checked repair. It reads logs, metrics and traces, names the most likely cause, and **links every statement to stored evidence that plain code has checked**. A person confirms the cause and approves the repair. In an isolated test shop on the same computer, AEGIS can then restart one service and use new telemetry to check whether the trouble is over. It changes no other system.

There are two ways to investigate:

| Incident with | How the cause is found | AI model |
|---|---|---|
| Stored telemetry (OpenTelemetry) | Fixed rules; the same data always gives the same answer | None |
| Pasted text, samples and collected faults | Gemini, or offline rules when Gemini is not available | Gemini |

> **Honest status.** This is a hackathon prototype, not an autonomous or production-ready tool.
> - **AEGIS does not detect incidents by itself.** A person reports them, or an Alertmanager webhook sends them.
> - **The rules for stored telemetry were tested with synthetic data only:** right cause in 20 of 23 live runs, and no false alarm in 30 runs ([details](docs/milestones/STAGE_2_2_IMPLEMENTATION.md)).
> - **The accuracy of the Gemini path is low:** the true service was in the top 3 for 3 of 10 injected faults (target 75%), and one of those 3 came from the offline rules. See [Results](#results-on-real-faults).

## Where the project stands

| Stage | What | Status on 28 December 2026 |
|---|---|---|
| 1 Core Platform | Login, companies, six roles, Gemini and offline analysis, approval, audit log | On staging. **The live site still runs an older version without companies** |
| 2.1 Better Data Collection | Continuous OpenTelemetry intake, Telemetry page, test shop | On staging, 110 of 110 checks |
| 2.2 Investigation Intelligence | Root cause by fixed rules, impact, timeline, related incidents, unchangeable evidence | Tested locally, accepted with one known limitation |
| 2.3 AI Investigation | Better AI support | Deferred |
| 3 Remediation and Recovery | Recommendation, approval, dry run, restart in the test shop, recovery check, report | Tested locally, waits for review |
| 4 Production Readiness | | Not started |

The order of the stages is fixed in [`docs/ROADMAP.md`](docs/ROADMAP.md).

---

## Try the live site in 3 minutes

The live site is Stage 1, before companies were added. It has no stored telemetry and no repair. To see those, [run AEGIS locally](#run-it-locally).

1. Open the [live site](https://aegis-incident-investigation.vercel.app) and click **Open platform**. **Create an account** (any email and a password of 10+ characters; use a password you use nowhere else), then sign in. The free API sleeps when idle, so the first request can take about a minute.
2. The **Dashboard** shows how far the platform can be trusted today: an accuracy confidence level with the rule behind it, claims checked, real faults scored (including the miss), and a rating with evidence for each area. Click **Open the workbench**.
3. Pick the sample incident *Checkout latency spike* and click **Run Investigation**. Watch the live steps: intake, bounded telemetry fetch, redaction, context control, Gemini request, evidence audit.
4. Open a hypothesis. Each claim lists evidence ids such as `l3` or `m2`; open them and see the exact log line or metric. A badge shows whether the citations were verified.
5. Click **Confirm Diagnosis** (or **Correct Diagnosis** / **Reject Hypothesis**), then **Approve Dry-Run** for the proposed action (or **Block Unsafe Action**). On the live site this is only a dry run: nothing is executed.
6. Click **Check recovery** to compare the telemetry before and after, and read the **Audit log** panel: every run and decision is recorded, with the account that did it. (**Run Evaluation** is disabled on the public site because it makes many model calls; it returns an error there by design.)
7. Optional: use **Incident intake** to submit your own alert text. Do not paste real or confidential data (see the data notice on the form).

The mode label always tells you what produced a result: `GEMINI`, `GEMINI + ADK AGENT`, or `OFFLINE RULES · NO MODEL` (a transparent rule-based fallback used when Gemini is unavailable or the daily cap is reached).

---

## Completion of the organizers' requirements: 67% on 13 December

**This number is old.** It was counted before companies, telemetry, the rule-based investigation and the repair were built, and it has not been counted again.

```
Overall    █████████████░░░░░░░  67%
Database   ██████████████████░░  88%
Safety     ███████████████░░░░░  76%
Frontend   ███████████████░░░░░  76%
Infra      ███████████████░░░░░  73%
Backend    █████████████░░░░░░░  66%
Gemini/AI  █████████████░░░░░░░  65%
Docs/demo  ███████████░░░░░░░░░  57%
Evaluation ███████████░░░░░░░░░  56%
```

From the 52-row tracker in [`docs/REQUIREMENTS_PROGRESS.md`](docs/REQUIREMENTS_PROGRESS.md) (our own assessment, not the organizers'). Each layer is an unweighted mean of its rows. The tracker has **not yet been re-scored** against the 13 December results, so some Evaluation rows may be out of date.

| Done | Still to do |
|---|---|
| Landing page, login, dashboard and workbench | Improve accuracy (3 of 10 top-3 today) |
| FastAPI + PostgreSQL, Gemini and ADK agent | Practitioner feedback |
| Citation verifier, redaction, approval gate, audit log | Demo video |
| Fault harness for the OpenTelemetry Demo, evaluation tooling | Memory-leak and Kafka scenarios (F03, F10) |
| Companies, telemetry intake, rule-based investigation, repair in the test shop | Release of these parts to the live site |

## Screenshots

**Investigation of stored telemetry** (28 December 2026, local run, synthetic data of the test shop):

| The incident at a glance | Observed facts and suspected cause |
|---|---|
| ![Workbench overview](docs/screenshots/08-workbench-overview.png) | ![Suspected cause](docs/screenshots/09-suspected-cause.png) |
| **Who was only affected** | **What happened when** |
| ![Service map with impact](docs/screenshots/10-service-map-impact.png) | ![Timeline](docs/screenshots/11-timeline.png) |
| **Evidence with checksum** | **On a phone** |
| ![Saved evidence](docs/screenshots/12-saved-evidence.png) | ![Three phone screens](docs/screenshots/13-phone.png) |

**Landing page and pasted text** (older, 13 December): taken in local mode (no backend) on a **synthetic fixture**. In the workbench shots Gemini returned HTTP 429 (rate limit), so they show the labelled **offline rule-based fallback**, not a model result.

| Landing page | Capabilities |
|---|---|
| ![Landing page](docs/screenshots/01-landing.jpg) | ![Capabilities](docs/screenshots/02-capabilities.jpg) |
| **Investigation with labelled fallback** | **Cited evidence and approval gate** |
| ![Workbench investigation](docs/screenshots/03-workbench-investigation.jpg) | ![Evidence and approval](docs/screenshots/04-evidence-approval.jpg) |

---

## The problem and our approach

During an incident, engineers search logs, metrics and traces by hand while alerts keep firing. Naive "ask an LLM about the logs" tools are fast but can invent causes and cannot show where a claim came from.

| Idea | How AEGIS does it |
|---|---|
| Never trust an unsupported claim | The model must cite telemetry item ids. A plain-code verifier checks each cited id exists and matches the claim's service. Unverified claims are flagged, not hidden. |
| Control cost and context (Gemini path) | Telemetry is capped per run: repeated lines are merged, long lines truncated, low-signal items dropped; the run reports items in vs. sent and real token counts. |
| Keep secrets out | Secrets and emails are redacted before the model and before the browser. |
| Show how a fault spread | A service map drawn by plain code from recorded calls: failed calls, services in trouble, and the last one in the chain. It is a hint, not a diagnosis. |
| Rules before guesses (stored telemetry) | Fixed rules find abnormal signals, follow the calls in the traces, and separate the cause from the services it affected. The answer is a suspected cause, "insufficient evidence" or "no fault found". The result is saved with a checksum and cannot be changed. |
| Investigate the same way every time (Gemini path) | Seven fixed checks run in plain code. Six run first and their findings go to the model; the last tests whether each answer is a cause or only a victim of a service it calls. If the first answer fails, the model is asked once to reconsider. |
| Keep companies apart | Each company has a private workspace with six roles and invitations by private link. The server checks membership and role on every request, the database refuses records that mix companies, and tests prove that one company cannot read or change another's data. |
| Humans decide | A server-enforced state machine: confirm / correct / reject first, then approve or block. Approving before confirming is refused by the server. |
| A restart is not a recovery | After a repair in the test shop, only new telemetry counts: Recovered, Partially recovered, Not recovered or Insufficient evidence. |
| Be honest about failure | Missing telemetry is disclosed, no data means no model call, Gemini failures fall back to a labelled offline analysis with retries and waits reported. |

## How it works

**Incidents with stored telemetry**

```mermaid
flowchart LR
  T[Logs, metrics, traces<br/>OpenTelemetry Collector] --> S[(Stored per company)]
  R[Person or<br/>alert webhook] --> I[Incident]
  S --> X[Fixed rules<br/>abnormal signals, calls, scoring]
  I --> X
  X --> E[Suspected cause, impact, timeline<br/>saved with a checksum]
  E --> H{Person confirms,<br/>corrects or rejects}
  H --> P[Recommendation<br/>1 of 4 allowed actions]
  P --> Q{Person approves<br/>or rejects}
  Q --> D[Dry run, then restart<br/>test shop only]
  D --> V[Recovery check<br/>with new telemetry]
  V --> O[Report]
```

The steps after the confirmation belong to Stage 3. Three of the four actions exist as a dry run only; the fourth, a restart, works only in the test shop.

**Incidents with pasted text**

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

### System architecture

```mermaid
flowchart TB
  U([On-call engineer]) --> W
  subgraph Web[Vercel]
    W[Next.js app<br/>landing, login, dashboard, workbench]
  end
  subgraph API[Render]
    F[FastAPI service<br/>login, companies, roles]
    N[Telemetry intake and<br/>rule-based investigation]
    M[Remediation<br/>approval, action, recovery]
    V[Redaction, context control,<br/>citation verifier, approval gate]
    A[Google ADK agent<br/>4 read-only tools]
  end
  subgraph Shop[Only on the computer that runs the demo]
    K[OpenTelemetry Collector]
    G2[Shop agent] --> TS[Test shop<br/>four services] --> K
  end
  DB[(PostgreSQL<br/>Neon / local Docker)]
  G[[Gemini 2.5 Flash]]
  W -->|HTTPS| F
  F --> N
  F --> M
  F --> V
  F --> A
  F --> DB
  K -->|OTLP + connection key| N
  M -->|restart one service| G2
  V --> G
  A --> G
  subgraph Lab[Team laptop]
    O[OpenTelemetry Demo<br/>microservices] --> H[Fault harness<br/>inject, collect, reset]
    O --> P[Prometheus / Jaeger / logs] --> H
  end
  H -->|incident files| F
```

### Data model

Main tables of migrations 001 to 011. The tables of Stage 3 (migration 012) are not in the picture.

```mermaid
erDiagram
  organizations ||--o{ memberships : has
  users ||--o{ memberships : "has a role in"
  organizations ||--o{ incidents : owns
  organizations ||--o{ telemetry_connections : owns
  telemetry_connections ||--o{ telemetry_records : receives
  investigations ||--o| investigation_snapshots : "saves its evidence in"
  incidents ||--o{ incident_links : "is related by"
  incidents ||--o{ telemetry_items : has
  incidents ||--o{ investigations : "investigated by"
  incidents ||--o{ decisions : receives
  investigations ||--o{ decisions : "decided on"
  incidents ||--o{ audit_log : records
  users ||--o{ sessions : opens
  eval_runs
```

### Evaluation flow

```mermaid
flowchart LR
  I[Inject one known fault] --> C[Collect bounded telemetry<br/>+ no-fault control window] --> R[Same redacted input]
  R --> S1[AEGIS]
  R --> S2[Raw-log Gemini baseline]
  R --> S3[Rule-based baseline]
  S1 & S2 & S3 --> M[Top-1 / top-3, time,<br/>tokens, citation validity]
  GT[(Ground truth<br/>hidden from analyzers)] --> M
```

**Gemini usage**

| Where | What |
|---|---|
| `backend/app/gemini.py`, `investigate.py` | One structured-JSON prompt over redacted telemetry. Retries with back-off and `Retry-After`, bounded attempts, counted in the result. |
| `backend/app/agent.py` (set `AEGIS_AGENT=adk`) | A Google ADK agent with four **read-only** tools (`query_logs`, `query_metrics`, `query_traces`, `list_changes`), each capped at 25 items. |
| `backend/app/baseline.py` | A plain "paste the logs, ask for the cause" prompt, used only as the evaluation baseline. |

Development uses `gemini-3.5-flash-lite` (`GEMINI_MODEL` in `.env.example`); the live site still requests `gemini-2.5-flash`. AEGIS records both the requested model and the one Google reports as having answered ([details](docs/EVALUATION.md#which-model-really-answered)). The key lives only in server settings, never in the browser or this repository.

**Data sent to Google.** Each model call carries the incident's alerts and the selected telemetry, redacted, and only the fields `id`, `kind`, `service`, `ts`, `text` and `value` of each item. We use the free tier, where Google states that content is used to improve its products (the paid tier is not), so only synthetic or demo-app data should be sent.

**Rate limits.** Limits are per Google project, depend on the usage tier and are shown in [Google AI Studio](https://aistudio.google.com/rate-limit); daily request quotas reset at midnight Pacific time ([rate limits page](https://ai.google.dev/gemini-api/docs/rate-limits), read 13 December 2026, which printed no figures for `gemini-2.5-flash`). We hit HTTP 429 in our own runs: AEGIS retries a bounded number of times and then falls back to the labelled offline analyzer.

**Stack:** Next.js 16 (App Router, React 19, TypeScript, Tailwind 4) · FastAPI + PostgreSQL 16 (psycopg) · Google ADK · Docker Compose · OpenTelemetry Demo with flagd fault injection · deployed on Vercel (web), Render (API) and Neon (database).

## Safety design

- **One action can really run, in one place.** AEGIS can restart one service of the isolated test shop on the same computer, after a confirmed cause, an approval that lasts 60 minutes, and a dry run. Everything else is a dry run or text. No cluster or Kubernetes credentials exist anywhere.
- **Known gap:** the same person can request and approve a repair.
- **Approval is server-enforced** and recorded in an append-only audit table (a PostgreSQL trigger blocks updates and deletes).
- **Redaction** before analysis and before display: emails, bearer tokens, JWTs, private key blocks, Google, AWS and GitHub key formats, passwords in connection strings and `password=`/`token=` style values. It is pattern matching, not a guarantee. Ground-truth labels never leave the server.
- **No cluster access** at all today; the read-only role a collector would need is written down in [`docs/LEAST_PRIVILEGE.md`](docs/LEAST_PRIVILEGE.md) (not applied).
- **Public-site limits** (`AEGIS_PUBLIC=1`): per-visitor and global rate limits, a daily Gemini cap that falls back to the offline analyzer, the evaluation run disabled, a request size limit. Covered by tests in `backend/tests/test_public.py`.
- **Login:** email and password accounts in PostgreSQL (salted scrypt hashes, server-side sessions in HttpOnly cookies, login throttling). Every run, decision and recovery check in the audit log carries the signed-in account. Prototype-grade: no password reset, email verification or multi-factor authentication.
- **Not provided:** protection against a determined abuser of the free public instance.

---

A step-by-step walk-through for judges (what to click and what each step shows) is in [`docs/JUDGE_GUIDE.md`](docs/JUDGE_GUIDE.md). What to say for each feature: [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md). Provenance and limits: [`docs/PROVENANCE_AND_LIMITATIONS.md`](docs/PROVENANCE_AND_LIMITATIONS.md). Our contribution versus the open-source demo: [`docs/CONTRIBUTION.md`](docs/CONTRIBUTION.md). Integration effort estimate: [`docs/INTEGRATION_EFFORT.md`](docs/INTEGRATION_EFFORT.md).

## Telemetry intake (Stage 2.1)

Services send logs, metrics and traces through an OpenTelemetry Collector. AEGIS keeps them separate per company and shows them on the Telemetry page, labelled as live, synthetic or historical. Tested with a [four-service test shop](lab/README.md) and on staging (110 of 110 checks); not on the live site. Since Stage 2.2, investigations use this data: [`docs/TELEMETRY_INVESTIGATIONS.md`](docs/TELEMETRY_INVESTIGATIONS.md). Details and limits: [`docs/TELEMETRY.md`](docs/TELEMETRY.md). Stages: [`docs/ROADMAP.md`](docs/ROADMAP.md), progress: [`docs/40_HOUR_EXECUTION_TRACKER.md`](docs/40_HOUR_EXECUTION_TRACKER.md).

| Health (synthetic test data) | One request through four services |
|---|---|
| ![Telemetry health](docs/screenshots/06-telemetry-health.png) | ![Trace](docs/screenshots/07-telemetry-trace.png) |

## Alerts in, audit out

- **Alert webhook** (FastAPI backend): `POST /api/webhooks/alertmanager` accepts a Prometheus Alertmanager notification, groups the firing alerts by service and alert name into one incident, and ignores resends. It is **off unless `AEGIS_WEBHOOK_TOKEN` is set**, and the caller sends that value as a bearer token. Alertmanager sends no telemetry, so such an incident reports "no data" until a relay adds `telemetryText` lines. Tested with automated requests, not with a running Alertmanager.
- **Audit export:** the audit trail of one incident downloads as CSV or JSON (`/api/audit/export?incidentId=...&format=csv`, links under the audit log).

## Assumptions we have not tested with practitioners

No on-call engineer has reviewed AEGIS ([questions prepared](docs/PRACTITIONER_FEEDBACK.md)). Until one has, the design rests on these assumptions:

1. An alert, or a small group of alerts, with a known time window is the starting point of an investigation.
2. Logs, metrics and traces for that window can be read through query APIs and carry a consistent service name.
3. Narrowing to a few candidate services with cited evidence is worth more to the engineer than a single confident answer.
4. Engineers will open the cited records and check them before confirming, and will not treat a "citations verified" badge as proof.
5. A human approval step before any change is acceptable during an incident.
6. Sending redacted telemetry to a hosted model is allowed by the organisation's data policy.

## Results on real faults

10 faults injected into the OpenTelemetry Demo, scored on 13 December 2026; requested model `gemini-2.5-flash`, served model not recorded ([why](docs/results/README.md)); every system got the same redacted telemetry. Full table: [`docs/results/eval-live-round2.md`](docs/results/eval-live-round2.md).

| Metric | Rule-based (no model) | Raw-log Gemini baseline | AEGIS |
|---|---|---|---|
| True cause ranked first | 0 of 10 | 1 of 10 | 1 of 10 |
| True cause in top 3 (target 75%) | 1 of 10 | 1 of 10 | **3 of 10** |
| Citations that exist and match | n/a | no citations | 94 of 94 |
| Median time | under 1 ms | 2.2 s | 3.0 s |
| Average input tokens | none | about 4,100 | about 5,800 |

**This section is about the Gemini path with pasted or collected data, not about the rule-based investigation of stored telemetry.** It is also from before the service map and the seven checks were added (25 December 2026); the newer version has not been scored on real faults yet.

**How to read this**
- **Accuracy is low, far below the target.** Do not rely on the top-ranked cause.
- AEGIS did better than the baseline on top 3 and no better on first place. The sample of 10 is too small to claim it is better.
- One AEGIS run (F12) got no model answer and used the offline rules, which found it at rank 3. Counting Gemini answers only, AEGIS had 2 of 9.
- Valid citations mean the evidence exists, **not** that the diagnosis is right.
- The demo ran on one laptop, and telemetry export timeouts from healthy services (for example `shipping`) are in the data. This may have distracted both systems; we have not tested that.
- F03 and F10 were not run. The 11 December run (`eval-live-all`) is **withdrawn**: our test setup had broken `product-catalog`.

Smaller checks: [two synthetic fixtures](docs/results/eval-fixtures-smoke.md) (a smoke test, not accuracy evidence) and [cost versus input size](docs/results/scaling-live.md). Targets are in [`docs/EVALUATION.md`](docs/EVALUATION.md).

## What is not done yet

- The live site does not have companies, telemetry, the rule-based investigation or the repair. Stage 3 waits for review; Stage 4 has not started.
- The rules for stored telemetry have never seen a real company's data. One known miss: a paused database is found, but called "errors" instead of "not reachable".
- Live repairs were tested with failing requests in `payment-service` only.
- Accuracy on real faults is low (see above). F03 (memory leak) cannot be observed by the current collector, and F10 (Kafka) needs the full demo, which the dev laptop cannot hold.
- No practitioner feedback collected yet ([plan and questions](docs/PRACTITIONER_FEEDBACK.md)); demo video not recorded.
- Login is prototype-grade (no password reset, email verification or multi-factor); free-tier instances sleep when idle.

The itemised status of all 52 requirements, with the percentage rules, is in [`docs/REQUIREMENTS_PROGRESS.md`](docs/REQUIREMENTS_PROGRESS.md).

---

## Run it locally

Requirements: Node 20+, Docker Desktop, Python 3.12 (for the backend). `npm run build` downloads fonts from Google, so build with an internet connection, for example before a demo.

```bash
npm install
npm run dev                 # http://localhost:3000 (landing); /dashboard and /workbench after sign-in
```

Without a backend the app uses built-in Next.js handlers with an offline analyzer, and there is no login. For the real stack:

```bash
docker compose up -d db                                  # PostgreSQL on localhost:5433
echo "BACKEND_URL=http://localhost:8000" > .env.development.local
```

Then the backend. **macOS and Linux:**

```bash
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
AEGIS_REQUIRE_AUTH=1 backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --port 8000
```

**Windows** (the `npm run backend:*` scripts work only here):

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:AEGIS_REQUIRE_AUTH="1"; npm run backend:dev
```

To see it with live data, start the test shop: [steps for the demo computer](docs/DEMO_SCRIPT.md#set-up-the-demo-computer).

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (git-ignored) to use Gemini; set `AEGIS_AGENT=adk` for the ADK agent.

| Command | Purpose |
|---|---|
| `npm run typecheck`, `npm run build` | type check and production build |
| `npm run workbench:test` | intake, approval gate, recovery, audit (Next.js side) |
| `npm run backend:test` | backend tests against a real throwaway PostgreSQL (needs the `db` container); 1080 at the Stage 3 milestone. macOS and Linux: `backend/.venv/bin/python -m pytest -c backend/pytest.ini backend/tests -q -W ignore` |
| `bash harness/demo/demo.sh` | the whole local demo: `check`, `setup`, `start`, `shop`, `orders`, `fault`, `stop` |
| [`harness/browser`](harness/browser/README.md) | checks of the pages in a real browser, computer and phone sizes |
| `npm run harness:test` | fault-harness self-tests (no Docker needed) |
| `npm run secret:scan` | fails if a file (with `-- --history`, any commit) holds something shaped like a secret |
| `npm run backend:eval` | evaluation CLI: AEGIS vs. baseline on collected incidents |

## Reproduce the evaluation

1. Start the OpenTelemetry Demo and inject a fault with the harness: [`harness/README.md`](harness/README.md). The 12 scenarios, flags and ground truths are in [`docs/SCENARIOS.md`](docs/SCENARIOS.md); flag names are checked against the demo source with `npm run harness:check-flags`.
2. `npm run fault:run -- F04` injects, waits, collects logs/metrics/traces and resets.
3. `npm run backend:eval` scores AEGIS and the baseline; results are saved to PostgreSQL and shown in the workbench.

## Repository map

| Path | What |
|---|---|
| `app/`, `components/`, `lib/` | Next.js app: landing page, `/login`, `/dashboard` (platform confidence), `/workbench`, `/telemetry`, `/company`, built-in fallback handlers |
| `backend/` | FastAPI service, Gemini and ADK integration, citation verifier, migrations, evaluation, tests; `app/intelligence/` holds the fixed rules, `app/remediation/` the repair (Stage 3) |
| `harness/` | fault-injection and telemetry-collection scripts for the OpenTelemetry Demo, 12-fault catalogue, browser checks, orders for the demo |
| `lab/` | four-service test shop that sends telemetry to AEGIS, known faults, the benchmark, and the repair demo (Stage 3) |
| `docs/` | [roadmap](docs/ROADMAP.md), [telemetry](docs/TELEMETRY.md), [investigation rules](docs/TELEMETRY_INVESTIGATIONS.md), [evaluation method](docs/EVALUATION.md), [scenarios](docs/SCENARIOS.md), [deployment](docs/DEPLOYMENT.md), [requirements status](docs/REQUIREMENTS_PROGRESS.md), [practitioner feedback plan](docs/PRACTITIONER_FEEDBACK.md), saved result files |
| `render.yaml`, `docker-compose.yml` | Render blueprint for the API; local PostgreSQL |

## Data provenance

Fixtures and the telemetry of the test shop are **synthetic** and labelled so in the UI. Collected incidents come from the open-source OpenTelemetry Demo running on a team laptop; their ground-truth labels are used for scoring only and are stripped before analysis. No client or employer data is used anywhere.

## Configuration

See `.env.example`. CI (`.github/workflows/ci.yml`) runs the secret scan, type check, tests and build on every pull request and on every push to `main`.

Server-side only: `GEMINI_API_KEY`, `GEMINI_MODEL`, `AEGIS_*` settings (the backend also reads `DATABASE_URL`). Browser-visible: `NEXT_PUBLIC_REPO_URL`, optional `NEXT_PUBLIC_FEEDBACK_URL`.
