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

1. Telemetry → Connections → New connection (owners and admins). Choose the environment and the kind of data.
2. Copy the key. It is shown once; AEGIS stores only its SHA-256 hash.
3. Add the exporter shown on the page to the Collector.

| Address | For |
|---|---|
| `POST /api/otlp/v1/logs`, `/metrics`, `/traces` | Collectors, with `Authorization: Bearer <key>`; protobuf or JSON, gzip allowed. Directly at the API, not through the website. |
| `GET /api/telemetry/overview` | connections, services, last received, refusals |
| `GET /api/telemetry/logs`, `/metrics`, `/traces`, `/traces/{id}`, `/records/{id}` | signed-in members of the company |
| `POST /api/telemetry/connections`, `DELETE /api/telemetry/connections/{id}` | create and revoke (owner, admin); both are written to the audit log |

## Rules

- **Company:** it comes from the key alone. Data that names another company or another environment than its connection is refused.
- **Kind of data:** live infrastructure, synthetic demonstration or historical test data. It is chosen for the connection, cannot be changed later, and is shown with every record. AEGIS cannot check whether the choice is true.
- **Original:** each record is stored as received next to its common form. A database trigger blocks changes. Repairs (for example an impossible time) are listed as `issues`. Secrets and email addresses are hidden when shown, by pattern matching, which can miss some.
- **Same record twice:** stored once and counted as repeated.
- **Late or unordered data:** sorted by its own time. The arrival time is kept too.
- **Partly bad requests:** good records are kept, bad ones are refused with a reason (OTLP partial success).
- **Refusals:** counted per hour, connection and reason, with one example. A request with an unknown key belongs to no company, so no company sees it.
- **Database not reachable:** AEGIS answers 503 and the Collector sends again.

## Limits

| Limit | Value | Setting |
|---|---|---|
| Kept for | 7 days | `AEGIS_TELEMETRY_DAYS` |
| Records per company | 100,000 (about 200 MB: 2 KB each, measured) | `AEGIS_TELEMETRY_MAX_RECORDS` |
| Metric series per connection | 1,000 | `AEGIS_TELEMETRY_MAX_SERIES` |
| One request | 2 MB packed, 8 MB unpacked, 10,000 records | fixed |
| Requests per minute | 240 per connection, 1,200 for all senders together | fixed |

When a company is full, new records are refused with a visible message; old ones are not deleted early. **Check the storage of your database plan before you connect several companies.**

## Known limits

- For trials, not for heavy traffic: records are single rows in PostgreSQL. The limit of 100,000 is reached in about two hours by services that send 14 records a second.
- Request counts are kept in the memory of one API server. With several servers each would count for itself.
- One busy sender can use up the limit shared by all senders.
- Exponential histograms are refused with a reason.
- Investigations do not use this telemetry yet. That belongs to Stage 2.2.
- AEGIS does not send telemetry about itself.
- Old data is deleted while new data arrives. If nothing arrives, it stays longer than the limit.
- Verified with the test shop in [`lab/`](../lab/README.md) on one machine. Not verified with a real company's systems or under load.
