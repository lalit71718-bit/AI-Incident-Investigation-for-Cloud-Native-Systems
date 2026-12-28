# AEGIS backend (FastAPI + PostgreSQL + Google ADK)

Prototype backend for the AEGIS workbench. It takes in telemetry, investigates incidents, guides an approved repair, and records evidence, decisions and audit entries in PostgreSQL. It never changes a company's system: the only action it can execute restarts a service of the isolated test shop ([how](../docs/STAGE_3_REMEDIATION.md)).

There are two kinds of investigation: fixed rules for stored telemetry (`app/intelligence/`, no model; `app/opinion.py` can ask Gemini for a [second opinion](../docs/GEMINI_SECOND_OPINION.md) afterwards), and Gemini or offline rules for pasted text (`app/investigate.py`). All addresses: [API.md](../docs/API.md).

## Run it

macOS and Linux: see the [main README](../README.md#local-installation). Windows, from the main folder of the repository:

```powershell
docker compose up -d db                 # PostgreSQL on localhost:5433
python -m venv backend\.venv            # Python 3.12 recommended
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm run backend:dev                     # FastAPI on http://localhost:8000 (migrates and seeds on start)
```

Or run the API in Docker too: `docker compose --profile api up -d --build`.

To make the UI use it, put `BACKEND_URL=http://localhost:8000` in `.env.development.local` and restart `npm run dev`. Without `BACKEND_URL` the UI uses the older built-in Next.js route handlers (JSON files).

## Tests

`npm run backend:test` on Windows, otherwise `backend/.venv/bin/python -m pytest -c backend/pytest.ini backend/tests -q -W ignore` from the main folder. Needs the `db` container; it creates and drops throwaway databases. Another server: `AEGIS_TEST_ADMIN_URL`. Covers redaction, citation verifier, offline analyzer, intake limits, decision gate, recovery check, Gemini retry/backoff with mocked HTTP (429 with Retry-After, 5xx, bounded attempts, no retry on 4xx), an ADK agent tool loop with a scripted model (no network), and the API against real PostgreSQL (migrations, seed, persistence, server-enforced approval gate, append-only audit trigger, collected-incident import, alert webhook, audit export and the model field allow-list), and also companies and roles, telemetry and its limits, the rule-based investigation, migrations, remediation and the agent of the test shop.

## Alert webhook

Off unless `AEGIS_WEBHOOK_TOKEN` is set. Alertmanager receiver configuration:

```yaml
receivers:
  - name: aegis
    webhook_configs:
      - url: https://your-api.example/api/webhooks/alertmanager
        http_config:
          authorization: { type: Bearer, credentials_file: /etc/alertmanager/aegis-token }
```

## Telemetry intake

`POST /api/otlp/v1/{logs,metrics,traces}` takes OpenTelemetry data with a connection key. Rules, limits and addresses: [`../docs/TELEMETRY.md`](../docs/TELEMETRY.md).

## Layout

| Path | What |
|---|---|
| `migrations/004_indexes.sql` | indexes for the per-incident lookups |
| `app/webhook.py` | groups Alertmanager alerts into one incident |
| `migrations/001_init.sql` | incidents, telemetry_items, investigations, decisions, audit_log (append-only trigger), eval_runs |
| `app/core.py` | redaction, citation verifier, offline analyzer, intake parser, decision gate, recovery check |
| `app/gemini.py` | one REST call, bounded retries, Retry-After, retry counters |
| `app/agent.py` | ADK agent with read-only `query_logs`, `query_metrics`, `query_traces`, `list_changes` tools (each capped at 25 items) |
| `app/investigate.py` | pipeline: single-prompt Gemini, or the ADK agent when `AEGIS_AGENT=adk`; offline fallback labelled honestly |
| `migrations/008_telemetry.sql` | connections, telemetry records (unchangeable), series, sources, refusals |
| `migrations/009_telemetry_limits.sql` | exact storage use per company, kept by triggers; stricter company ownership; date of the last key change |
| `app/otlp.py` | reads OpenTelemetry requests and brings records into one form; no database |
| `app/telemetry_store.py`, `app/telemetry_routes.py` | storage, limits and queries; addresses for collectors and people |
| `migrations/010_…`, `011_…`, `app/intelligence/` | rule-based investigation of stored telemetry, saved evidence and related incidents ([how it works](../docs/TELEMETRY_INVESTIGATIONS.md)) |
| `app/run_routes.py` | their addresses |
| `app/tenancy.py`, `app/org_routes.py`, `migrations/007_…` | companies, roles, rights and invitations |
| `migrations/015_gemini_opinions.sql`, `app/opinion.py` | second opinions of Gemini: what is sent, the checks, the comparison with the rules |
| `migrations/012_remediation.sql` | requests, dry runs, executions and recovery checks, with the rules that must never fail |
| `app/remediation/` | recommendation, list of actions, approval and execution, recovery check, report ([how it works](../docs/STAGE_3_REMEDIATION.md)) |
| `app/remediation_routes.py` | their addresses |
| `app/main.py`, `app/repo.py` | HTTP endpoints and database access |

## Honest status

- Gemini (single prompt and ADK agent) has been run with a real key on synthetic fixtures and on collected faults. Retry/back-off and the ADK tool loop are also covered by mock and scripted-model tests. Retries inside the ADK path are not counted yet.
- Gemini path: the true cause was in the top 3 for 3 of 10 injected faults ([results](../docs/results/eval-live-round2.md)). Rule-based path: tested with synthetic data only ([record](../docs/milestones/STAGE_2_2_IMPLEMENTATION.md)).
- Very deeply nested data or characters that cannot be stored give a server error at some addresses outside remediation ([API.md](../docs/API.md#errors)).
- `/api/evaluate` is served by this backend; running it is disabled when `AEGIS_PUBLIC=1`.
- Production on Render runs Stage 1 and staging Stage 2.1; Stages 2.2 and 3 are not deployed (`../docs/DEPLOYMENT.md`). Public mode has rate limits and a daily Gemini cap in public mode (`app/guard.py`).
- Login (`app/auth.py`, `app/auth_routes.py`): email and password, salted scrypt hashes, server-side sessions in HttpOnly cookies, login throttling; the audit log records the signed-in account. No password reset, email verification or multi-factor authentication. Required when `AEGIS_REQUIRE_AUTH=1` or on a public deployment.
- `/api/platform` returns the evidence behind the dashboard's confidence levels (`app/platform_status.py`).
