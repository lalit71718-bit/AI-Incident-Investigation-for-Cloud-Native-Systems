# AEGIS

**When a cloud system breaks, AEGIS finds the service that started it, shows the proof, and waits for a person before anything changes.**

Team **404BRAIN** · CODERED'26 · Problem Statement 02, *AI Incident Investigation for Cloud-Native Systems* (NTT DATA / Niveus)

[**Open the live site**](https://aegis-incident-investigation.vercel.app) · [Judge guide, 10 minutes](docs/JUDGE_GUIDE.md) · [Demo script](docs/DEMO_SCRIPT.md) · [Test results](#results) · [Try it](#try-it)

![The first page replays a real run of the test shop: three services report errors, and only payment-service started it](docs/screenshots/19-home.png)

> **Honest status: a prototype, not ready for production.** It was tested only with our own test systems and synthetic customers. It can really repair only our own test shop, on one computer. The live site has no test shop, so nothing can be repaired there.

## Contents

| Part | Sections |
|---|---|
| **What it is** | [Problem](#the-problem) · [How it works](#how-it-works) · [In pictures](#in-pictures) · [Features](#what-works-today) · [Where Gemini is used](#where-gemini-is-used) · [Results](#results) |
| **Use it** | [Try it](#try-it) · [Connect your app](#connect-your-app) · [Local installation](#local-installation) · [Test shop](#test-shop-and-demo) · [Settings](#environment-variables) |
| **How it is built** | [Architecture](#architecture) · [Security](#companies-and-security) · [Project structure](#project-structure) · [Tests](#tests) |
| **Status** | [Roadmap](#roadmap) · [Limitations](#limitations) · [Contributing](#contributors-and-contributing) · [All documents](docs/README.md) |

## The problem

One service breaks, and every service in front of it reports errors too. The alert comes from a victim, not from the cause. Engineers then search logs, metrics and traces of many services by hand. A language model that reads pasted logs is fast, but it can invent a cause, and nobody can see where its claim came from.

AEGIS follows three rules:

1. **Show the proof** for every claim.
2. **Say so** when the proof is not enough.
3. **Let a person decide.**

## How it works

```mermaid
flowchart LR
  S["Your app, your website,<br/>your code changes"] --> D["1 · Notice<br/>the trouble"]
  D --> I["2 · Follow it<br/>to the start"]
  I --> P["3 · Save<br/>the proof"]
  P --> H{"4 · A person<br/>decides"}
  H -->|yes| R["5 · Repair through<br/>Git and the pipeline"]
  R --> C["6 · Check<br/>with new data"]
  C -.-> S
  P -.-> G["Gemini:<br/>second opinion"]
  P -.-> M["Slack and email"]
```

| Step | What happens |
|---|---|
| **1.&nbsp;Notice** | Once a minute AEGIS checks every service that sends data, and opens your website. A sign must be there twice in a row; a website must fail three times |
| **2.&nbsp;Follow** | Fixed rules compare the time of the trouble with the time before. The traces prove which service calls which. A service whose errors are explained by another one loses points |
| **3.&nbsp;Save** | Every sentence links to the record behind it. The saved proof has a checksum, and the database refuses to change it |
| **4.&nbsp;Decide** | A person confirms, corrects or rejects the cause. A person with the right role approves the repair |
| **5.&nbsp;Repair** | First a dry run that changes nothing. Then, only in our test shop, AEGIS takes the bad version back or restarts a service |
| **6.&nbsp;Check** | "The repair worked" is not enough. AEGIS compares up to five minutes of new requests with the time before, and only then says *recovered* |

An investigation has one of three answers: **a suspected cause**, **not enough evidence** (AEGIS says what is missing), or **no fault found**. How sure it is, it says in a word with reasons, never as a probability.

Read more: [investigation](docs/TELEMETRY_INVESTIGATIONS.md) · [detection and messages](docs/MONITORING.md) · [repair](docs/STAGE_3_REMEDIATION.md) · [the whole story of one bad release](docs/RELEASE_STORY.md)

## In pictures

One recorded incident of our test shop, 28 December 2026. A new version could not handle UPI payments. The customers were synthetic, the crash was real, and a test script pressed the buttons.

| Find the cause | See who was only affected |
|---|---|
| ![Investigation: payment-service is the cause, with the measured facts](docs/screenshots/20-investigation.png) | ![Service map: the failure starts in payment-service and travels back to two other services](docs/screenshots/21-service-map.png) |
| **Open the proof** | **Repair, and check that it works again** |
| ![Saved proof with a correct checksum](docs/screenshots/22-proof.png) | ![Repair: 41 percent of the payments failed before, none after](docs/screenshots/23-repair.png) |

## What works today

**Notice**

| Feature | Notes |
|---|---|
| **Automatic detection** in every service that sends data | Failed requests, slow answers, new errors, crashes, full memory, silence, refused sign-ins ([rules and limits](docs/MONITORING.md)) |
| **Website checks** | Up to 5 public addresses per company, opened every minute |
| **Messages in Slack and by email** | For critical and high problems. Five serious faults begin with **URGENT** and say what broke, why probably, and what to check first |

**Understand**

| Feature | Notes |
|---|---|
| **Investigation with fixed rules** | Likely cause, reasons for and against, who is affected, timeline, similar incidents. The same data always gives the same answer |
| **Live service map** | Draws itself from the data, for any kind of platform |
| **Code changes** | From GitHub and from your pipeline: what was changed shortly before the trouble |
| **AI agent** | A second opinion with Gemini, for synthetic data |

**Decide and repair**

| Feature | Notes |
|---|---|
| **Decision and repair** | Suggestion, approval, dry run, execution in the test shop, check with new data, report ([how](docs/STAGE_3_REMEDIATION.md)) |
| **Audit log** | Can only grow; export as CSV or JSON |

**Prepare**

| Feature | Notes |
|---|---|
| **Failure rehearsal** | Would AEGIS find the cause, if this service failed tomorrow? It adds pretend failures to a temporary copy of the normal data, investigates them, and says which data is missing. Nothing real is broken ([how](docs/FAILURE_REHEARSAL.md)) |
| **Set-up in four steps** | Website, app, Slack, team. One command connects a Node.js or Next.js app |
| **Companies and roles** | Separate workspaces, six roles, invitations by private link. One website belongs to one company. An owner can close a company and open it again; nothing is deleted |

### What can really be executed

| Action | Executed? |
|---|---|
| Take a new version back, through Git and the pipeline | **Yes, only in the isolated test shop**, and only when the pipeline told AEGIS which commit went live |
| Restart one service | **Yes, only in the isolated test shop** on the same computer |
| Give a service more capacity, bring a database back | No, dry run only |

Execution is off by default and always off on a public server. AEGIS runs no free commands and holds no credentials of any cluster.

## Where Gemini is used

| Feature | Model | What Gemini gets | If Gemini does not answer |
|---|---|---|---|
| **AI agent**: reads the saved evidence of an incident with read-only tools, then writes what happened, the likely cause and the next steps | `GEMINI_MODEL` | Measured values, error lines and changed lines, **from synthetic data only**. Up to 14 tool calls | The page says so. The result of the fixed rules stays |
| **Pasted text**: investigates telemetry that a person pastes, or the built-in samples | `GEMINI_MODEL`, with one request; or a Google ADK agent with `AEGIS_AGENT=adk` | The pasted text, after known secrets are hidden | Labelled offline rules answer |

**Which model:** the default in the code is `gemini-2.5-flash`, and `.env.example` sets `gemini-3.5-flash-lite`. Google sends requests for the first one to the second since 1 December 2026, so the page of the AI agent shows the model that really answered. The AI agent was measured with `gemini-3.5-flash-lite`.

**What Gemini does not do:** it does not notice incidents, does not name the official cause, does not send the messages, and cannot change anything. Plain code checks its report: a service or a proof that does not exist is removed, and numbers that were not in the data are marked. AEGIS uses the free tier, where Google may use the content to improve its products. Details: [AI_AGENT.md](docs/AI_AGENT.md).

## Results

We break our own systems on purpose, so we know the true cause. The misses are counted too.

| Test | Result | Read it with this in mind |
|---|---|---|
| **Three different platforms**, 11 faults, 4 healthy copies ([details](docs/results/platform-test.md)) | Noticed **9 of 11**, right cause named in **6 of 11**, no false alarm | The right answers were saved in Git before the run. One run, small platforms, one computer |
| The same recorded data again, after improvements | Noticed 10 of 11, cause named in 8 of 11, no false alarm | **Not a blind test:** the rules were improved with this data in view |
| **Three demo websites**, 9 faults ([details](lab/demo-sites/README.md)) | The message named the right part in **9 of 9**, the Investigation page in **5 of 9**. No false alarm | Our own small programs, one computer, each fault once |
| **Our test shop**, 30 live runs ([details](lab/benchmark/README.md)) | Right cause in **20 of 23**, no false alarm | Our own shop, synthetic orders. The 3 misses are one known fault, a paused database |
| **Failure rehearsal**, compared with real failures of a small food shop ([details](docs/FAILURE_REHEARSAL.md)) | As predicted in **6 of 6** with complete data, and in 5 of 5 with missing data | "As predicted" also counts a wrong answer that was predicted. The 5 of 5 came after a correction with the same recordings; the first version had 7 of 8 |
| **AI agent (Gemini)**, 6 faults it had not met before ([details](docs/AI_AGENT.md#measured)) | Right in **5 of 6**; the rules also 5 of 6 | Small, generated faults. When two things broke at once, it named only one |
| **Gemini with pasted text**, 10 faults of the OpenTelemetry Demo ([details](docs/results/eval-live-round2.md)) | True cause among the first three answers in **3 of 10**; Gemini with raw logs 1 of 10 | Far below our target of 75%. One of the three came from the offline rules |
| **Simple guesses** on 84 generated faults ([details](lab/benchmark/README.md)) | "Most error lines" was right 6 times, "worst numbers" 22 times, the rules of AEGIS 84 times | **Not independent:** the same author wrote the rules and the faults |

None of this shows how good AEGIS is on a real company's system.

## Try it

| Way | You need | You see |
|---|---|---|
| [**Live site**](https://aegis-incident-investigation.vercel.app) | A browser | The built-in samples, and **Rehearsal** with a dummy shop. Follow the [judge guide](docs/JUDGE_GUIDE.md). The free server sleeps when idle: the first page can take a minute |
| [**Three demo websites**](lab/demo-sites/README.md) | Node.js 22.15 or newer | A shop, a hospital and a wallet on your computer. You break them with a button, and the live AEGIS has to find out why. Connect them 35 minutes before a show |
| [**Local installation**](#local-installation) | Node.js, Python, Docker | The whole platform on your computer |
| [**Test shop**](#test-shop-and-demo) | The local installation | Everything, with a real repair |

## Connect your app

1. An owner or admin opens **Set-up**, step 2, and makes a **connection**. Its key is shown once.
2. Choose a way:

| Way | For |
|---|---|
| **One command** | Node.js and Next.js. It checks the key, installs the helper and changes the start command. For Render and Vercel there is one block of settings to paste; those two were not tried yet |
| **My coding assistant does it** | A text for Claude Code, Cursor or Copilot, without the key. Not tried yet |
| **By hand** | Node.js, Python, Java and .NET, directly or through an OpenTelemetry Collector. .NET was not tested |

3. The page notices by itself when data arrives.

The key alone decides the company, the environment and the kind of data. Logs, metrics and traces go to `/api/otlp/v1/…`. AEGIS hides known patterns of secrets **before** it stores a record, and keeps records for 7 days, up to 100 MB per company. All rules: [TELEMETRY.md](docs/TELEMETRY.md).

## Local installation

You need Git, Node.js 20.9 or newer, Python 3.12 and Docker. `npm run build` downloads fonts from Google, so it needs the internet. All commands run in the main folder of the repository.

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

## Environment variables

Copy `.env.example` to `.env` (git ignores it) and fill in only what you need. Nothing is required for a local start.

| Variable | Used by | Meaning |
|---|---|---|
| `BACKEND_URL` | Website | Address of the backend, without a slash at the end |
| `NEXT_PUBLIC_REPO_URL` | Website | Link to the repository, visible in the browser |
| `DATABASE_URL` | Backend | PostgreSQL; the default is the local Docker database |
| `AEGIS_REQUIRE_AUTH` | Backend | `1` requires a login. Always use it on a server |
| `AEGIS_PUBLIC` | Backend | `1` turns on login and the limits for a public server, and turns off execution |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Backend | For the AI agent and pasted text. Without a key, only the rules answer |
| `AEGIS_AGENT` | Backend | `adk` uses the Google ADK agent for pasted text |
| `AEGIS_WEBHOOK_TOKEN` | Backend | Not needed for alerts of a company: those use its telemetry connection key. Turns on the older webhook of the Original workspace |
| `AEGIS_TELEMETRY_*`, `AEGIS_SNAPSHOT_*` | Backend | Limits for telemetry and saved evidence |
| `AEGIS_DEMO_CONTROL_*` | Backend | The four settings of the repair demo. Never on a server |

All variables with their defaults: [`.env.example`](.env.example). Never commit a key or a database address.

## Architecture

```mermaid
flowchart TB
  U([Engineer]) --> W[Next.js website]
  W -->|/api, same address| F[FastAPI backend]
  S[Your services] --> C[OpenTelemetry Collector]
  C -->|OTLP + connection key| F
  H[GitHub and your pipeline] -->|what was changed| F
  F -->|opened every minute| X[Your website]
  subgraph B[Inside the backend]
    T[Telemetry intake]
    Q[Automatic detection<br/>once a minute]
    I[Rule-based investigation]
    R[Remediation]
    O[AI agent, read only<br/>checked by code]
    G[Pasted-text investigation]
  end
  F --> B
  B --> D[(PostgreSQL)]
  O -.->|measured values, synthetic data only| M[[Gemini, optional]]
  G -.->|redacted text only| M
  B -->|urgent messages| N[Slack and email]
  R -.->|restart, or take a release back| A[Agent of the test shop<br/>same computer only]
```

| Layer | Technology |
|---|---|
| Website | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 |
| Backend | Python 3.12, FastAPI, psycopg 3 |
| Database | PostgreSQL; tested on 16.16 and 18.7 |
| Telemetry | OpenTelemetry (OTLP over HTTP), OpenTelemetry Collector |
| AI | Google Gemini: the [AI agent](docs/AI_AGENT.md) and pasted text (there with an optional Google ADK agent) |
| Test environment | Docker Compose: a four-service test shop, Collector, Jaeger |
| Hosting | Vercel (website), Render (backend), Neon (database) |

More diagrams (the way of an incident, the parts, the data model, the evaluation): [ARCHITECTURE.md](docs/ARCHITECTURE.md).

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
- **AI:** real data is never sent to a model by the AI agent.
- **Audit log:** a database trigger blocks changes and deletion. Refused steps of a repair are recorded too.
- **Public server:** limits per visitor and for all, a daily Gemini limit, and a size limit for requests.

There was no outside security audit. Known gaps are under [Limitations](#limitations).

## Project structure

| Path | Content |
|---|---|
| `app/`, `components/`, `lib/` | Website: pages, parts of pages, and small built-in handlers that work without the backend |
| `backend/app/` | Backend. `intelligence/` is the rule-based investigation, `remediation/` the repair |
| `backend/migrations/` | Database migrations 001 to 018; `rollback/` has the scripts to remove 010 to 018 by hand |
| `backend/tests/` | Backend tests, with a real PostgreSQL |
| `lab/` | The test shop, the three demo websites, three other test platforms, known faults, the repair demo, the recordings for the rehearsal, and the benchmark |
| `harness/` | The demo script, end-to-end, browser and page checks, secret scan, and fault injection for the OpenTelemetry Demo |
| `public/connect.mjs` | The command that connects an app |
| `data/` | Synthetic samples and recorded incidents of our own demo system |
| `docs/` | [All documents](docs/README.md), with a note on which are current and which are history |
| `render.yaml`, `docker-compose.yml` | Backend on Render; local PostgreSQL |

## Tests

| Command | Checks |
|---|---|
| `backend/.venv/bin/python -m pytest -c backend/pytest.ini backend/tests -q -W ignore` | Backend; needs the `db` container. Windows: `npm run backend:test` |
| `backend/.venv/bin/python -m pytest lab/benchmark -q -W ignore` | Benchmark tools |
| `npm run typecheck` and `npm run build` | Types and production build |
| `npm run workbench:test` | Logic of the pages |
| `npm run harness:test` | Fault harness |
| `npm run secret:scan` | Secrets in files; with `-- --history` in all commits |
| `npm test` in `lab/demo-sites` | The three demo websites |
| [harness/browser](harness/browser/README.md) | Pages in a real browser, Chromium and WebKit (the engine of the iPhone) |
| `harness/end-to-end.py` | From arriving telemetry to a person's decision; usage in the file |

**Latest state, 29 December 2026:** GitHub Actions passed on `main` at commit `760dce9`, with 1,467 backend tests. 294 of 294 page checks passed in Chromium, on desktop, tablet and phone sizes; they were run before the pages for the rehearsal and the one-command set-up were added. One page check (two people deciding at once) depends on timing and failed in some earlier runs. The accepted Stage 3 version has its own [record](docs/milestones/STAGE_3_IMPLEMENTATION.md#last-corrections-after-the-acceptance-audit).

GitHub Actions runs the secret scan, types, page logic, harness, build and backend tests for pull requests and for pushes to `main`. It does not run the browser, end-to-end benchmark-tool or demo-website tests.

## Roadmap

| Stage | Name | Status on 29 December 2026 |
|---|---|---|
| 1 | Core Platform | Built. In `main`, which the live site follows, since 28 December 2026 |
| 2.1 | Better Data Collection | Passed on staging, 110 of 110 checks. In `main` |
| 2.2 | Investigation Intelligence | Accepted, with the known limitation S05. In `main` |
| 2.3 | AI Investigation | **Started** on 28 December 2026: an AI agent as a second opinion, for synthetic data only. Not accepted yet |
| 3 | Remediation and Recovery | **Accepted.** In `main`; execution works only with the local test shop |
| 4 | Production Readiness | **Not started** |

The order is fixed: [ROADMAP.md](docs/ROADMAP.md). Evidence for each stage: [milestone records](docs/README.md#milestone-records).

## Limitations

**Investigation**
- **S05, a paused database:** AEGIS named the right database in all 3 live runs, but called the failure "errors" instead of "not reachable". This benchmark target was missed and is an accepted limitation of Stage 2.2.
- In 30 live runs with known faults, AEGIS named the right cause in 20 of 23 and raised no false alarm. In 20 unseen variants it was right in 10 of 14; the other four runs ended with a server error that was corrected afterwards. **All data was synthetic, and the unseen variants were generated by Claude, so this is no accuracy for real systems.**
- **Three platforms broken on purpose:** 2 of 11 faults were not noticed at the first try, and 3 of the 9 noticed ones did not get the right cause ([details](docs/results/platform-test.md)).
- **Message and Investigation page can differ:** when a service stopped completely, the message named it in our test, but the Investigation page named the service that calls it ([details](lab/demo-sites/README.md#what-aegis-found-in-our-test)).
- **Failure rehearsal:** measured with one small shop only. A green box means that the data is good enough for this kind of failure. It is not a promise.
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
