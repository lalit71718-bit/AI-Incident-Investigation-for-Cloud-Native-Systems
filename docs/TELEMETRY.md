# Telemetry: how logs, metrics and traces reach AEGIS

```mermaid
flowchart LR
  S[Your services] -->|OTLP: logs, traces| C[OpenTelemetry Collector]
  S -->|/metrics, read by the<br/>Collector's Prometheus receiver| C
  C -->|OTLP over HTTP<br/>+ connection key| A[AEGIS API<br/>/api/otlp/v1/...]
  C -.->|optional| J[Jaeger]
  A --> D[(PostgreSQL)]
  D --> P[Telemetry page<br/>one company only]
```

AEGIS speaks the OpenTelemetry protocol (OTLP over HTTP) and nothing else. Any sender of OTLP works; Prometheus metrics come through the Collector. AEGIS has no Prometheus remote-write or query address.

## Connect

**The easy way: the Set-up page (`/start`).** It opens after a company was created, and every page links to it until the monitoring is complete. An owner or admin chooses the language and gets ready commands with the key; the page notices by itself when data arrives and names what is missing.

- **Up to 5 services** can send directly to AEGIS, only with settings: `OTEL_EXPORTER_OTLP_ENDPOINT=<api>/api/otlp` and `OTEL_EXPORTER_OTLP_HEADERS="authorization=Bearer%20<key>"`. More would come near the limit of 240 requests a minute.
- **More services** send to one Collector, and only the Collector knows the key.
- **One command** (Node.js, Next.js): `public/connect.mjs`, served by the website. It checks the key, installs the helper, adds `aegis.cjs` (or `instrumentation.ts` for Next.js), changes the start command and saves the settings in a file that git ignores. For Render, Vercel and other servers the page shows one block of settings to paste.
- **My coding assistant does it**: a text for Claude Code, Cursor or Copilot, without the key. **By hand**: the commands for every language, as before.
- Tested on 29 December 2026 on one computer: Express with `require` and with `import`, a pnpm project and Next.js all arrived with their own names. The steps on Render and Vercel follow their documentation and were not tried there. The text for assistants was not tried either.
- Tested on 28 December 2026 with small real programs and the commands of the page: Python (Flask), Node.js and Java directly, Python and Node.js through the Collector. **.NET was not tested.** `console.log` and `print` are not sent.
- Fault test the same day, with Python and Node.js programs connected only with these commands (test data, on one computer): after 32 minutes of normal traffic every request to `payment` failed. AEGIS opened an incident after 1 minute 43 seconds and named `payment`, not the two services that failed with it. The AI agent named it too. This was one loud fault; small faults can be missed.
- **Storage:** one request through three services took about 30 KB, so 100 MB are full after about 3,300 such requests. Then nothing new is stored until old records expire, and the page says so. A busy system needs more room or fewer traces.

By hand:

1. Telemetry → Connections → New connection (owners and admins). Choose the environment and the kind of data.
2. Copy the key. It is shown once; AEGIS stores only its SHA-256 hash.
3. Add the exporter shown on the page to the Collector.

| Address | For |
|---|---|
| `POST /api/otlp/v1/logs`, `/metrics`, `/traces` | Collectors, with `Authorization: Bearer <key>`; protobuf or JSON, gzip allowed. Directly at the API, not through the website. |
| `GET /api/telemetry/overview` | connections, services, last received, refusals |
| `GET /api/telemetry/logs`, `/metrics`, `/traces`, `/traces/{id}`, `/records/{id}` | signed-in members of the company |
| `POST /api/telemetry/connections`, `DELETE /api/telemetry/connections/{id}` | create and revoke (owner, admin) |
| `POST /api/telemetry/connections/{id}/key` | new key for the same connection (owner, admin); the old one stops at once |

Creating, revoking and replacing are written to the audit log. Keys do not expire by themselves; the page suggests a new one after 90 days.

## Rules

- **Company:** it comes from the key alone. Data that names another company or another environment than its connection is refused.
- **Kind of data:** live infrastructure, synthetic demonstration or historical test data. It is chosen for the connection, cannot be changed later, and is shown with every record. AEGIS cannot check whether the choice is true.
- **Original:** each record is stored next to its common form. A database trigger blocks changes. Everything that differs from what was sent is listed as `issues`, for example an impossible time.
- **Secrets:** passwords, keys, tokens and email addresses are replaced *before* a record is stored, so the database never holds them. The record is then marked `secrets_hidden`. This is pattern matching, which can miss some: do not log secrets.
- **Same record twice:** stored once and counted as repeated.
- **Late or unordered data:** sorted by its own time. The arrival time is kept too.
- **Partly bad requests:** good records are kept, bad ones are refused with a reason (OTLP partial success).
- **Refusals:** counted per hour, connection and reason, with one example. A request with an unknown key belongs to no company, so no company sees it.
- **Database not reachable:** AEGIS answers 503 and the Collector sends again.

## Limits

| Limit | Value | Setting |
|---|---|---|
| Kept for | 7 days after arrival | `AEGIS_TELEMETRY_DAYS` |
| Stored per company | 100,000 records and 100 MB, whichever comes first | `AEGIS_TELEMETRY_MAX_RECORDS`, `AEGIS_TELEMETRY_MAX_MB` |
| Stored for all companies together | 400 MB | `AEGIS_TELEMETRY_TOTAL_MB` |
| Metric series, service names per company | 2,000 and 300 | `AEGIS_TELEMETRY_MAX_SERIES`, fixed |
| One request | 1 MB packed, 4 MB unpacked, 10,000 records | fixed |
| One request, expanded | 16 MB when each record is counted with its resource; 200,000 objects, lists and numbers in lists | fixed |
| One record | 64 KB with its resource | fixed |
| Requests per minute | 240 per connection, 480 per company | fixed |
| Requests at the same time | 4 per company, 24 for all; one is processed at a time | fixed |
| Requests without a valid key | 60 per minute and address; this never affects valid keys | fixed |

**Storage limits are exact.** Database triggers count records and bytes in the same transaction that stores or deletes them, and a lock lets only one request check and use the free space. If only part of a request fits, that part is stored and the rest is refused. The size is measured in the database before compression, with 600 bytes added per record for the row and its indexes. In a test with random, repeated and large records it was 337 MB counted for 283 MB on disk.

**Answers to a sender**

| Answer | Meaning | Does a Collector send again? |
|---|---|---|
| 200 with `partialSuccess` | some records were refused, with the reasons | no |
| 400, 401, 403, 408, 413, 415 | the request cannot be accepted like this; nothing was stored | no |
| 429, 503 | too fast, too many at once, or the database did not answer; nothing was stored | yes |
| 507 | the storage is full; nothing was stored | no |

Nothing of a refused request is stored, also when it fails halfway. A batch that is too large is lost, so keep `max_size` as shown on the page.

## Deleting old records

Records older than the retention time are deleted by a task in the API: 30 seconds after every start, every 6 hours, and at most every 10 minutes while data arrives. It does not need incoming data. When a company is full, AEGIS first deletes its expired records and then tries the new ones again, so a full company recovers by itself as soon as its records expire. Records that have not expired are never deleted to make room.

It deletes 5,000 records at a time. If it fails, what was deleted stays deleted, the page shows a message, and it tries again after 5 minutes; the intake goes on. While a free server sleeps nothing is deleted; that happens after the next start.

## Database changes and how to undo them

Migration 008 creates the telemetry tables. Migration 009 adds the storage count, the size of each record, the date of the last key change, and foreign keys that tie series, sources and refusals to the company of their connection. Both change telemetry tables only and run by themselves when the API starts. Each runs in one transaction: if it fails, nothing of it stays and the API does not start.

**Normal way back: deploy the earlier version again.** Leave the tables. The version before Stage 2.1 ignores them; this was tested.

Removing them by hand is not needed for that. If you want to, first create a database backup (in Neon: a branch), stop the API, and run one of these.

Undo only 009. Telemetry stays. Only for a version that has 008 but not 009:

```sql
BEGIN;
DROP TRIGGER telemetry_records_added ON telemetry_records;
DROP TRIGGER telemetry_records_removed ON telemetry_records;
DROP FUNCTION telemetry_usage_add(), telemetry_usage_remove();
DROP TABLE telemetry_usage;
ALTER TABLE telemetry_records DROP COLUMN size_bytes;
ALTER TABLE telemetry_series   DROP CONSTRAINT telemetry_series_owner,   ADD CONSTRAINT telemetry_series_connection_id_fkey   FOREIGN KEY (connection_id) REFERENCES telemetry_connections (id) ON DELETE CASCADE;
ALTER TABLE telemetry_sources  DROP CONSTRAINT telemetry_sources_owner,  ADD CONSTRAINT telemetry_sources_connection_id_fkey  FOREIGN KEY (connection_id) REFERENCES telemetry_connections (id) ON DELETE CASCADE;
ALTER TABLE telemetry_failures DROP CONSTRAINT telemetry_failures_owner, ADD CONSTRAINT telemetry_failures_connection_id_fkey FOREIGN KEY (connection_id) REFERENCES telemetry_connections (id) ON DELETE CASCADE;
ALTER TABLE telemetry_connections DROP CONSTRAINT telemetry_connections_owner, DROP COLUMN key_changed_at, DROP COLUMN last_received_at;
DELETE FROM schema_migrations WHERE version = '009_telemetry_limits.sql';
COMMIT;
```

Undo 008 and 009. **This deletes all telemetry and all connection keys**, and nothing of Stage 1:

```sql
BEGIN;
DROP TABLE telemetry_usage, telemetry_failures, telemetry_sources, telemetry_series, telemetry_records, telemetry_connections;
DROP FUNCTION telemetry_usage_add(), telemetry_usage_remove(), telemetry_evidence_immutable();
DELETE FROM schema_migrations WHERE version IN ('008_telemetry.sql', '009_telemetry_limits.sql');
COMMIT;
```

`telemetry_items` belongs to Stage 1 and must stay. If a version with these migrations starts afterwards, it applies them again.

## Known limits

- For trials, not for heavy traffic: records are single rows in PostgreSQL. The limit of 100,000 is reached in about two hours by services that send 14 records a second.
- Request counts, the list of keys and the rule "one request at a time" live in the memory of one API server. With several servers each has its own. The storage limits hold for all together.
- One request at a time also means that a company with slow, large requests can make others wait. A sender that waits longer than 20 seconds gets 503 and sends again.
- Telemetry of one company is separated by the server's queries and by foreign keys. PostgreSQL row-level security is not used.
- If the database is directly changed by hand to revoke a key, the next request with it is refused, because the key is checked again before anything is stored.
- Exponential histograms are refused with a reason.
- Investigations use this telemetry since Stage 2.2: [TELEMETRY_INVESTIGATIONS.md](TELEMETRY_INVESTIGATIONS.md).
- AEGIS does not send telemetry about itself.
- Verified with the test shop in [`lab/`](../lab/README.md), locally and on staging, and with overload tests in a 512 MB container on one machine. The limits and the deletion of expired records were not tested on staging. Not verified with a real company's systems. Full record: [Stage 2.1 milestone](milestones/STAGE_2_1_FINAL_VERIFICATION.md).
