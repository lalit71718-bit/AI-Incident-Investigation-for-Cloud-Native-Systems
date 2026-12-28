# AEGIS: evidence-backed incident investigation for cloud-native systems

Team **404BRAIN** · CODERED'26 · Problem Statement 02, *AI Incident Investigation for Cloud-Native Systems* (NTT DATA / Niveus)

AEGIS helps a team through a cloud incident, from a reported problem to a checked repair. It collects logs, metrics and traces, names a suspected cause with fixed rules, and links every statement to saved evidence. Gemini can judge the same evidence as an independent second opinion, and plain code checks what it says. A person confirms the cause and approves the repair. AEGIS then checks new telemetry to see whether the trouble is really over.

![A checked recovery in the Workbench](docs/screenshots/08-remediation-recovered.png)

> **Honest status: a prototype, not ready for production.**
> - It does **not** detect incidents by itself. A person reports one, or an alert webhook sends it.
> - Only **two** actions can really be executed, and only in our isolated test shop: taking a new version back through Git and the pipeline, and restarting a service. All others are a dry run.
> - Stages 2.2 and 3 were tested with **synthetic data on development machines**. No customer and no on-call engineer has validated AEGIS.
> - The [live site](https://aegis-incident-investigation.vercel.app) follows `main` and has these stages since 28 December 2026. It has no test shop, so nothing can be executed there. For the full demo, [run AEGIS locally](#local-installation).

**Contents:** [Problem](#the-problem) · [Features](#what-works-today) · [Architecture](#architecture) · [Investigation](#how-an-investigation-works) · [Repair](#how-a-repair-works) · [Security](#companies-and-security) · [Installation](#local-installation) · [Configuration](#environment-variables) · [Tests](#tests) · [Roadmap](#roadmap) · [Limitations](#limitations) · [Contributing](#contributors-and-contributing) · [All documents](docs/README.md)

## The problem

When a cloud system breaks, engineers search logs, metrics and traces of many services by hand while alerts keep coming. The service that raises the alert is often only a victim of another one. Asking a language model about pasted logs is fast, but it can invent a cause, and nobody can see where a claim came from.

AEGIS answers with three rules: **show the evidence for every claim, say so when the evidence is not enough, and let a person decide.**

## What works today

| Feature | Stage | Notes |
|---|---|---|
| Accounts, companies, six roles, invitations by private link | 1 | Every company has its own separate workspace. Emails with the link are [optional](docs/DEPLOYMENT.md#invitation-emails-optional) |
| Continuous intake of logs, metrics and traces (OpenTelemetry) | 2.1 | One connection key per sender; the Telemetry page shows health, logs, metrics and traces |
| Investigation of stored telemetry with fixed rules | 2.2 | Suspected cause, service impact, timeline, recovery, related incidents. **No AI model** |
| **Second opinion of Gemini** on the saved evidence | after 3 | Gemini is not told what the rules found. Code checks every cited item and compares both. It decides nothing. [How it works](docs/GEMINI_SECOND_OPINION.md) |
| Saved evidence with a checksum | 2.2 | The database refuses to change or delete it |
| Recommendation, approval, dry run, execution, recovery check, report | 3 | Execution only for a restart and for taking a release back, only in the test shop |
| **From the bad release back to a healthy shop** | after 3 | The pipeline tells AEGIS what changed, an alert opens the incident, and after a yes the change goes back through Git and the pipeline. [The story](docs/RELEASE_STORY.md) |
| Audit log that can only grow | 1 to 3 | With export as CSV or JSON |
| Investigation of **pasted text** with Gemini, or offline rules without a key | 1 | A separate, older path; [low accuracy](#limitations) |

### In pictures

The test shop, 28 December 2026, local run, synthetic data. More in the [demo script](docs/DEMO_SCRIPT.md).

| The incident at a glance | Observed facts and suspected cause |
|---|---|
| ![Workbench overview](docs/screenshots/08-workbench-overview.png) | ![Suspected cause](docs/screenshots/09-suspected-cause.png) |
| **Who was only affected** | **What happened when** |
| ![Service map with impact](docs/screenshots/10-service-map-impact.png) | ![Timeline](docs/screenshots/11-timeline.png) |
| **Evidence with checksum** | **On a phone** |
| ![Saved evidence](docs/screenshots/12-saved-evidence.png) | ![Three phone screens](docs/screenshots/13-phone.png) |

## Architecture

```mermaid
flowchart TB
  U([Engineer]) --> W[Next.js website]
  W -->|/api, same address| F[FastAPI backend]
  S[Your services] --> C[OpenTelemetry Collector]
  C -->|OTLP + connection key| F
  subgraph B[Inside the backend]
    T[Telemetry intake]
    I[Rule-based investigation]
    R[Remediation]
    O[Second opinion<br/>checked by code]
    G[Pasted-text investigation]
  end
  F --> B
  B --> D[(PostgreSQL)]
  O -.->|measured values, no conclusions| M[[Gemini, optional]]
  G -.->|redacted text only| M
  R -.->|restart, or take a release back| A[Agent of the test shop<br/>same computer only]
```

| Layer | Technology |
|---|---|
| Website | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 |
| Backend | Python 3.12, FastAPI, psycopg 3 |
| Database | PostgreSQL; tested on 16.16 and 18.7 |
| Telemetry | OpenTelemetry (OTLP over HTTP), OpenTelemetry Collector |
| AI | Google Gemini `gemini-3.5-flash-lite`: second opinion on saved evidence, and pasted text. Optional Google ADK agent for pasted text |
| Test environment | Docker Compose: a four-service test shop, Collector, Jaeger |
| Hosting | Vercel (website), Render (backend), Neon (database) |

More diagrams (the way of an incident, the parts, the data model, the evaluation): [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How telemetry is collected

1. An owner or admin creates a **connection** on the Telemetry page and gets a key, which is shown once. AEGIS stores only its hash.
2. An OpenTelemetry Collector sends logs, metrics and traces to `/api/otlp/v1/{logs,metrics,traces}` with this key.
3. The key alone decides the company, the environment and the kind of data: live, synthetic or historical.
4. AEGIS hides known patterns of secrets **before** it stores a record, and keeps the original record next to its common form.

Records are kept for 7 days, with exact limits per company. All rules and limits: [TELEMETRY.md](docs/TELEMETRY.md).

## How an investigation works

1. A person reports an incident: start, optional end, environment and kind of data.
2. AEGIS reads the telemetry of that time and of the time before it.
3. Fixed rules mark what is abnormal: errors, response time, CPU, memory, reachability, database, log lines.
4. The traces prove which service calls which. AEGIS never connects two services only because they failed at the same time.
5. Each possible cause gets points for and against it. The result is one of three answers:

| Answer | Meaning |
|---|---|
| Suspected cause | The evidence fits. It is a hypothesis until a person confirms it |
| Insufficient evidence | No cause is named; AEGIS says what is missing |
| No fault found | Enough requests, nothing abnormal |

**Root cause and service impact.** A service whose failures are explained by a service it calls loses points. So AEGIS separates the suspected cause from services that are *directly* or *indirectly* affected, and draws this on the service map. Confidence is a word with reasons, never a probability.

**The engine is deterministic.** It never calls Gemini or any other model: the same saved evidence always gives the same answer. Rules, limits and examples: [TELEMETRY_INVESTIGATIONS.md](docs/TELEMETRY_INVESTIGATIONS.md).

**Second opinion.** After the rules, a person can ask Gemini about the same saved evidence. It gets the measured values, but not the points or the cause that the rules found. AEGIS checks every cited item, service and number, shows whether both agree, and saves the opinion. Diagnosis, approval and repair never depend on it: [GEMINI_SECOND_OPINION.md](docs/GEMINI_SECOND_OPINION.md).

**Pasted text** goes the older way of Stage 1: redaction, one Gemini request (or offline rules), a check in plain code that every cited record exists, and a dry-run text at most. It is not the deferred Stage 2.3. AEGIS uses Gemini's free tier, where Google may use the content to improve its products, so use only synthetic data with it.

## How a repair works

1. A person **confirms** the suspected cause. AEGIS then **recommends** an action from the saved evidence.
2. Someone **requests** the action; an authorized person **approves** or rejects it.
3. A **dry run** simulates it.
4. In the test shop only, the approved action is **executed**.
5. AEGIS compares new telemetry with the time before (**recovery check**) and writes a **report**.

- **Approval:** an owner, admin, manager or SRE decides, with a reason. An approval ends after 60 minutes.
- **Dry run:** a simulation. It checks five conditions, shows risk and expected effect, and changes nothing. It is needed before every execution.
- **Execution:** the person types the name of the service. All conditions are checked again. A request can be executed once.

**What can actually be executed**

| Action | Executed? |
|---|---|
| Restart one service | **Yes, only in the isolated test shop** on the same computer |
| Take the new version back, through Git and the pipeline | **Yes, only in the isolated test shop**, and only when the pipeline told AEGIS which commit went live shortly before ([how](docs/RELEASE_STORY.md)) |
| Give the service more capacity | No, dry run only |
| Bring the database back | No, dry run only |

Execution is off by default and always off on a public server (`AEGIS_PUBLIC=1`). AEGIS runs no free commands and holds no credentials of any cluster.

**A successful execution is not a recovery.** They are two different results. "The restart worked" says only that the container started again. Whether the trouble is over is decided by comparing up to 5 minutes before with 5 minutes after:

| Recovery result | Meaning |
|---|---|
| Recovered | Everything that was abnormal is normal, and nothing new is wrong |
| Partially recovered | Better, but not normal |
| Not recovered | What users feel is still abnormal |
| Insufficient evidence | Too little new telemetry to say |

Even "Recovered" means that the trouble ended *after* the action, not that it ended *because of* it. All rules: [STAGE_3_REMEDIATION.md](docs/STAGE_3_REMEDIATION.md). Reports of real test runs: [docs/results/stage3/final](docs/results/stage3/final).

## Companies and security

| Role | Read | Report, investigate, request, dry run | Confirm a cause, approve, execute | Manage people |
|---|---|---|---|---|
| Owner | yes | yes | yes | yes |
| Admin | yes | yes | yes | yes, except owners |
| Engineering Manager, SRE / DevOps Engineer | yes | yes | yes | no |
| Developer | yes | yes | no | no |
| Auditor | yes | no | no | no |

- **Separation:** the server checks membership and role on every request of a company. The database also refuses decisions and results that mix two companies. PostgreSQL row-level security is not used.
- **Sign-in:** passwords as salted scrypt hashes, sessions in HttpOnly cookies, limited sign-in attempts.
- **Secrets:** known patterns are hidden before storage, before a model and before the browser. Pattern matching can miss some.
- **Audit log:** a database trigger blocks changes and deletion. Refused steps of a repair are recorded too.
- **Public server:** limits per visitor and for all, a daily Gemini limit, and a size limit for requests.

There was no outside security audit. Known gaps are under [Limitations](#limitations).

## Project structure

| Path | Content |
|---|---|
| `app/`, `components/`, `lib/` | Website: pages, parts of pages, and small built-in handlers that work without the backend |
| `backend/app/` | Backend. `intelligence/` is the rule-based investigation, `remediation/` the repair |
| `backend/migrations/` | Database migrations 001 to 015; `rollback/` has the scripts to remove 010 to 015 by hand |
| `backend/tests/` | Backend tests, with a real PostgreSQL |
| `lab/` | The test shop, known faults, the repair demo and the benchmark |
| `harness/` | The demo script, end-to-end, browser and page checks, secret scan, and fault injection for the OpenTelemetry Demo |
| `data/` | Synthetic samples and recorded incidents of our own demo system |
| `docs/` | [All documents](docs/README.md), with a note on which are current and which are history |
| `render.yaml`, `docker-compose.yml` | Backend on Render; local PostgreSQL |

## Local installation

You need Git, Node.js 20 or newer, Python 3.12 and Docker. `npm run build` downloads fonts from Google, so it needs the internet. All commands run in the main folder of the repository.

**The short way on macOS and Linux.** One script installs AEGIS and starts it with a test company, two logins and the test shop, ready for the repair demo. Details: [set up the demo computer](docs/DEMO_SCRIPT.md#set-up-the-demo-computer).

```bash
bash harness/demo/demo.sh setup
bash harness/demo/demo.sh start
bash harness/demo/demo.sh shop
```

The steps below do the same by hand, without the demo.

**1. Install**

```bash
npm install
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements.txt
```

**2. Start the database** (PostgreSQL 16 on port 5433)

```bash
docker compose up -d --wait db
```

**3. Start the backend** on http://localhost:8000. It applies all missing migrations by itself.

```bash
AEGIS_REQUIRE_AUTH=1 backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --port 8000
```

**4. Start the website** in a second window, then open http://localhost:3000

```bash
echo "BACKEND_URL=http://localhost:8000" > .env.development.local
npm run dev
```

Create an account and a company with an invented name.

**On Windows (PowerShell)** the backend steps are:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
$env:AEGIS_REQUIRE_AUTH="1"; npm run backend:dev
```

Create the file `.env.development.local` in an editor, with the line `BACKEND_URL=http://localhost:8000`. Windows PowerShell can save it in a format that Next.js does not read.

The scripts `npm run backend:*` have Windows paths and work only there.

- Without `BACKEND_URL` the website works alone with samples and offline rules: no login, no companies, no telemetry.
- For a production build: `BACKEND_URL=http://localhost:8000 npm run build`, then the same address before `npm start`. The address is fixed at build time.

### Database and migrations

The backend applies the files in `backend/migrations/` in order, once each, when it starts. If one fails, none of them stays and the backend does not start. There is no separate command.

- **Another database:** set `DATABASE_URL`. Migrations run on it at once, so never point a local backend at staging or production.
- **Start only one new backend at a time** on a database that still needs migrations.
- **Going back** and what each migration changes: [release checklist](docs/STAGING_RELEASE_CHECKLIST.md#migrations).

## Environment variables

Copy `.env.example` to `.env` (git ignores it) and fill in only what you need. Nothing is required for a local start.

| Variable | Used by | Meaning |
|---|---|---|
| `BACKEND_URL` | Website | Address of the backend, without a slash at the end |
| `NEXT_PUBLIC_REPO_URL`, `NEXT_PUBLIC_FEEDBACK_URL` | Website | Links, visible in the browser |
| `DATABASE_URL` | Backend | PostgreSQL; the default is the local Docker database |
| `AEGIS_REQUIRE_AUTH` | Backend | `1` requires a login. Always use it on a server |
| `AEGIS_PUBLIC` | Backend | `1` turns on login and the limits for a public server, and turns off execution |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Backend | Second opinion and pasted text. Without a key there is no second opinion, and offline rules answer pasted text |
| `AEGIS_AGENT` | Backend | `adk` uses the Google ADK agent for pasted text |
| `AEGIS_WEBHOOK_TOKEN` | Backend | Not needed for alerts of a company: those use its telemetry connection key. Turns on the older webhook of the Original workspace |
| `AEGIS_TELEMETRY_*`, `AEGIS_SNAPSHOT_*` | Backend | Limits for telemetry and saved evidence |
| `AEGIS_DEMO_CONTROL_*` | Backend | The four settings of the repair demo. Never on a server |

All variables with their defaults: [`.env.example`](.env.example). Never commit a key or a database address.

## Test shop and demo

The test shop is four small services with invented orders, a Collector and Jaeger. With AEGIS running:

1. **Telemetry → Connections → New connection:** environment `lab`, kind of data "Synthetic demonstration". Copy the key.
2. Start the shop:

```bash
AEGIS_CONNECTION_KEY=<key> docker compose -f lab/compose.yaml up -d --build --wait
```

3. Send orders and check what arrived:

```bash
AEGIS_EMAIL=<email> AEGIS_PASSWORD=<password> python3 lab/check.py
```

On Linux without Docker Desktop, start the backend with `--host 0.0.0.0`, or the shop cannot reach it.

- **Known faults and the full repair demo**, with 25 minutes of normal orders before and about 13 minutes for the run: [lab/README.md](lab/README.md#remediation-demo).
- **What to show and say:** [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). For the live site: [JUDGE_GUIDE.md](docs/JUDGE_GUIDE.md).

## Tests

| Command | Checks |
|---|---|
| `backend/.venv/bin/python -m pytest -c backend/pytest.ini backend/tests -q -W ignore` | Backend; needs the `db` container. Windows: `npm run backend:test` |
| `backend/.venv/bin/python -m pytest lab/benchmark -q -W ignore` | Benchmark tools |
| `npm run typecheck` and `npm run build` | Types and production build |
| `npm run workbench:test` | Logic of the pages |
| `npm run harness:test` | Fault harness |
| `npm run secret:scan` | Secrets in files; with `-- --history` in all commits |
| [harness/browser](harness/browser/README.md) | Pages in a real browser, Chromium and WebKit (the engine of the iPhone) |
| `harness/end-to-end.py` | From arriving telemetry to a person's decision; usage in the file |

Results of the accepted version, 28 December 2026: 1138 backend tests on PostgreSQL 16.16 and on 18.7, 106 browser checks, 44 end-to-end checks and 84 benchmark-tool tests, all passed. One browser check (two people deciding at once) failed in some earlier runs because of its timing and can fail again. Details: [Stage 3 record](docs/milestones/STAGE_3_IMPLEMENTATION.md#last-corrections-after-the-acceptance-audit).

GitHub Actions runs the secret scan, types, page logic, harness, build and backend tests for pull requests and for pushes to `main`. It does not run the browser, end-to-end or benchmark-tool tests.

## Roadmap

| Stage | Name | Status on 28 December 2026 |
|---|---|---|
| 1 | Core Platform | Built. In `main`, which the live site follows, since 28 December 2026 |
| 2.1 | Better Data Collection | Passed on staging, 110 of 110 checks. In `main` |
| 2.2 | Investigation Intelligence | Accepted, with the known limitation S05. In `main` |
| 2.3 | AI Investigation | **Deferred.** Not implemented |
| 3 | Remediation and Recovery | **Accepted.** In `main`; execution works only with the local test shop |
| 4 | Production Readiness | **Not started** |

The order is fixed: [ROADMAP.md](docs/ROADMAP.md). Evidence for each stage: [milestone records](docs/README.md#milestone-records).

## Limitations

**Investigation**
- **S05, a paused database:** AEGIS named the right database in all 3 live runs, but called the failure "errors" instead of "not reachable". This benchmark target was missed and is an accepted limitation of Stage 2.2.
- In 30 live runs with known faults, AEGIS named the right cause in 20 of 23 and raised no false alarm. In 20 unseen variants it was right in 10 of 14; the other four runs ended with a server error that was corrected afterwards. **All data was synthetic, and the unseen variants were generated by Claude, so this is no accuracy for real systems.**
- **Second opinion of Gemini:** its accuracy is not measured yet with a real key. The checks prove that cited evidence exists and belongs to the service, not that the reasoning is right.
- **Pasted text with Gemini:** the true cause was in the top 3 for only 3 of 10 injected faults (target 75%), and one of the three came from the offline rules ([results](docs/results/eval-live-round2.md)).

**Repair**
- Live repairs were tried only with errors and slowness in `payment-service`.
- One person may request and approve the same repair. The report says so.
- A recovery is watched for 5 minutes. A later relapse is not noticed.

**Security and operation**
- **Shared request limits:** one visitor cannot use up the shared sign-in limit through the website. Somebody who calls the API directly and invents a new visitor address for every request, or who has many addresses, still can. Five wrong passwords a minute also block that one account for up to a minute.
- Refused steps of a repair have no limit in the audit log.
- No password reset, email verification or multi-factor sign-in. Anyone can create an account.
- Request limits live in the memory of one server, and two backends must not run migrations at the same time.
- Not tested with many users at once, or with a hosted database for Stages 2.2 and 3. Free servers sleep when nobody uses them.

**Not tested with practitioners** ([questions prepared](docs/PRACTITIONER_FEEDBACK.md)). The design assumes that an incident starts from an alert with a known time, that services have the same name in logs, metrics and traces, that a few candidates with evidence help more than one confident answer, that engineers open the cited records, that an approval step is acceptable during an incident, and that company rules allow redacted text to go to a hosted model.

## Contributors and contributing

| Contributor | Area |
|---|---|
| [@lalit71718-bit](https://github.com/lalit71718-bit) | Project owner: backend, investigation, remediation, test shop, migrations, releases |
| [@Ankushkushwaha1](https://github.com/Ankushkushwaha1) | Website, browser checks, demo, documentation and presentation |

1. Make a branch from the agreed base. Never push to `main` or `staging` directly: **a push to `main` deploys to production.**
2. Talk to the owner of an area before you change it, and to both before you change an API, a migration or this file.
3. Run the tests of the parts you changed, and `npm run secret:scan`.
4. Open a pull request that says what changed, how it was tested and what failed.
5. Do not change benchmark results, milestone results or applied migrations. Write a correction next to them.
6. Use invented data only: no customer data, keys or database addresses.

Open work and the order of merging: [release checklist](docs/STAGING_RELEASE_CHECKLIST.md). What is ours and what comes from open source: [CONTRIBUTION.md](docs/CONTRIBUTION.md). The repository has no license file yet.
