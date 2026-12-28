# Integration effort estimate

> Written in December 2026 for the first version. Since Stage 2.1, a customer can also send telemetry with an OpenTelemetry Collector and a connection key, which would replace most of step 3 ([TELEMETRY.md](TELEMETRY.md)). The estimate was not made again.

Requirement S3. **This is the team's estimate, not a measurement.** No integration has been done at a real organisation. The figures are for one engineer who knows the stack, are rounded to the nearest half day, and exclude procurement, security review and waiting time, which usually dominate in practice.

## What AEGIS needs from a customer environment

Read-only access to three things, for one bounded time window around an alert: metrics (Prometheus-style query API), traces (Jaeger or Tempo-style query API), and logs (Loki, OpenSearch or a log API). Plus the alert text itself. Nothing is written back; remediation is a dry-run proposal that a human confirms.

## Estimate

| Step | Work | Estimate |
|---|---|---|
| 1. Deploy | Run the backend container and the web app (one Docker image plus a PostgreSQL database; `render.yaml` and `docs/DEPLOYMENT.md` show one way) | 0.5 day |
| 2. Gemini access | Provision a key or Vertex AI access under the organisation's data policy; set model and daily cap | 0.5 day plus approval time |
| 3. Telemetry connectors | Replace the harness collector with connectors for the customer's metric, trace and log stores. The incident format (`harness/collect.mjs`, `backend/app/investigate.py`) is a flat list of items with id, kind, service, time and text, so each connector only maps to that. | 2 to 4 days for the first stack, 1 to 2 days for each further one |
| 4. Service names | Map the customer's service and label names to what the connectors emit | 0.5 to 1 day |
| 5. Alert trigger | An Alertmanager webhook already creates a grouped incident (`backend/app/webhook.py`, tested with automated requests only). Remaining: connect it to the real alerting tool and fetch telemetry for the alert window | 0.5 to 1 day |
| 6. Redaction rules | Review and extend the redaction patterns for the organisation's identifiers and secret formats; test against a sample of real log lines | 1 to 2 days |
| 7. Access control | Replace the prototype login with the organisation's single sign-on | 1 to 2 days |
| 8. Validation | Replay 10 to 20 past incidents with known causes, review the ranked output with the on-call team, tune context limits | 3 to 5 days |

**Total: about 10 to 16 working days of engineering for a first integration, plus approvals.** A read-only pilot on one team's alerts is realistic after steps 1 to 6.

## Cost and size

Gemini cost per investigation is reported by `python -m app.evaluate` when prices are set (`GEMINI_PRICE_IN_PER_M`, `GEMINI_PRICE_OUT_PER_M`); none is assumed here. Context control caps what is sent to the model per incident, so cost grows with the number of incidents and not with the size of the estate; this was only demonstrated on synthetic scaling data.

## What this estimate does not cover

Security and legal review, data residency decisions, on-call process changes, training, and any action execution. Executing remediation in a customer's environment would be a separate project with its own safety case and is out of scope for this prototype.
