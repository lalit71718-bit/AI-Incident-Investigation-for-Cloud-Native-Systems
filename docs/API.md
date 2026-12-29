# Addresses of the backend

All start with `/api`. The website passes them on, except the telemetry intake, the webhook and the health check, which are called directly at the backend. A running backend also shows them at `/docs`; that page can be read without a login.

**Company:** taken from the signed-in session. If a person is in several companies, the header `x-aegis-org` names one, and it must be one of their own. Incidents and requests of another company are "not found".

**Rights:** *read* = every role. *investigate* = all except auditors. *decide* = Owner, Admin, Manager, SRE. *manage* = Owner and Admin.

## Accounts and companies

| Address | Use | Right |
|---|---|---|
| `GET /health` | Is the server running? Does not touch the database | open |
| `POST /auth/signup`, `/auth/login`, `/auth/logout`; `GET /auth/me` | Account and session | open |
| `POST /orgs`, `/orgs/switch` | Create (`name`, and `website` if there is one) or choose a company. A website that is already on AEGIS gives 409 `website_taken`, and `companies` lists the ones of this person that have it. A name this person already has in the list gives 409 `name_taken` in the same way | signed in |
| `GET /orgs/workspace` | People, roles, invitations with their status (only for those who manage people) | read |
| `PATCH /orgs/current` | Rename the company | manage |
| `POST /orgs/close` | Close the company for everyone. Checks, alerts, keys, GitHub messages and invitations stop; nothing is deleted | owner |
| `GET /orgs/closed`, `POST /orgs/reopen` | The closed companies you own; open one again (`orgId`) | signed in, owner |
| `PATCH`, `DELETE /orgs/members/{user}` | Change a role, remove a person. Everyone may leave | manage |
| `POST /orgs/invitations`, `DELETE /orgs/invitations/{invitation}` | Invite (also by email, if set up), withdraw | manage |
| `POST /orgs/invitations/{invitation}/resend` | New link and new end date for a waiting or expired invitation; the old link stops working | manage |
| `POST /invitations/preview` | What an invitation link offers | open |
| `POST /invitations/{answer}` | Accept or decline | signed in |

## Incidents and investigations

| Address | Use | Right |
|---|---|---|
| `POST /incidents` | Report an incident, with `telemetryScope` or pasted text | investigate |
| `GET /investigate` | Samples and incidents of the company | read |
| `POST /investigate` | Start an investigation: `incidentId` | investigate |
| `GET /incidents/{incident}/runs`, `/runs/{run}` | Saved investigations with their evidence | read |
| `GET /incidents/{incident}/related`, `/related/{other}` | Related incidents, comparison of two | read |
| `POST /incidents/{incident}/related/{other}` | Accept, reject or reopen a suggestion | decide |
| `GET /decisions` | Decisions and audit entries of an incident | read |
| `POST /decisions` | Confirm, correct, reject, acknowledge; approve or block a dry-run text | decide |
| `POST /recovery` | Recovery check for **pasted** text | decide |
| `GET /audit/export` | Audit log of an incident as `csv` or `json` | read |
| `POST /webhooks/alertmanager` | Alerts of Prometheus Alertmanager. With a connection key: an incident of that company with its stored telemetry, or a part of the incident that the automatic detection has open for the same environment. With `AEGIS_WEBHOOK_TOKEN`: the Original workspace, without stored telemetry | connection key or that token |

Fields, answers and limits: [TELEMETRY_INVESTIGATIONS.md](TELEMETRY_INVESTIGATIONS.md#use).

## Remediation

Under `/incidents/{incident}/remediation`, and `GET /orgs/remediation-history`. See [STAGE_3_REMEDIATION.md](STAGE_3_REMEDIATION.md#api).

## Telemetry

| Address | Use | Right |
|---|---|---|
| `POST /otlp/v1/logs`, `/metrics`, `/traces` | Intake (OTLP over HTTP) | connection key |
| `GET /telemetry/overview`, `/logs`, `/metrics`, `/traces`, `/traces/{trace}`, `/records/{record}` | Read telemetry | read |
| `GET /telemetry/map` | The live map of one environment (`environment`, `source`; without them the one that sent data last): parts, calls, and where the trouble is | read |
| `GET /telemetry/snapshots` | Storage used by saved evidence | read |
| `POST /telemetry/connections`, `DELETE /telemetry/connections/{connection}`, `POST /telemetry/connections/{connection}/key` | Create, revoke, new key | manage |

Rules and answers to senders: [TELEMETRY.md](TELEMETRY.md).

## Monitoring and alerts

| Address | Use | Right |
|---|---|---|
| `GET /monitoring` | Live checks with their last result, where alerts go. The Slack address is never returned | read |
| `GET /setup` | How far the set-up of the company is, and which data arrives. Never a key | read |
| `POST /monitoring/checks`, `DELETE /monitoring/checks/{check}` | Add (`name`, `url`) or remove a live check. 409 `website_taken` as for `POST /orgs` | manage |
| `PATCH /monitoring/alerts` | `email` on or off for the company, `slackUrl` to connect, `null` to disconnect | manage |
| `POST /monitoring/alerts/test` | A test to Slack and to the person who asks | manage |
| `POST /monitoring/slack/start`, `/monitoring/slack/finish` | Connect Slack: the address of Slack's page, and the answer (`code`, `state`) | manage |
| `PATCH /monitoring/me` | `muted`: no alert emails for me | read |
| `PATCH /monitoring/detection` | Automatic detection on or off (`watch`) for one `environment` and `source` | manage |
| `GET /monitoring/rehearsal` | The newest failure rehearsal of the company (kept in memory only), the dummy shops, and the environments that send data | read |
| `POST /monitoring/rehearsal` | Start one: `environment` and `source`, or `demo` (a dummy shop), and then `demo` with `real: true` to compare with the real failures. 409 `busy` | investigate |
| `POST /monitoring/github`, `DELETE /monitoring/github/{id}` | Prepare a GitHub repository (the answer holds the address and, once, the secret) or remove it | manage |
| `POST /webhooks/github/{id}` | For GitHub: `push` and `ping` | signature |
| `GET /incidents/{incident}/agent`, `POST /incidents/{incident}/agent` | The newest report of the [AI agent](AI_AGENT.md); ask for a new one (answer 202, it runs in the background) | read; investigate |
| `GET /incidents/{incident}/changes` | Code changes around the beginning of an incident | read |
| `POST /incidents/{incident}/ack` | "I'm on it". The first person counts | investigate |

How it works and its limits: [MONITORING.md](MONITORING.md).

## Numbers and evaluation

| Address | Use | Right |
|---|---|---|
| `GET /stats`, `/platform`, `/evaluate` | Figures of the dashboard, last evaluation of the Gemini path | read |
| `POST /evaluate` | Run that evaluation. Refused on a public server | investigate |

## Errors

Refusals are JSON with `error`, often with `code`: 400 invalid, 401 no login, 403 no right, 404 not found, 409 wrong state or changed meanwhile, 413 larger than 256 KB, 425 too early, 429 too many, 503 database or server busy, 507 telemetry storage full (a full storage for saved evidence is a 409).

Malformed data (invalid JSON, more than 32 objects or lists inside each other, characters that the database cannot store, values of the wrong kind) is refused with 400 at every address that reads JSON, before anything is stored. One check does this: `backend/app/body.py`. The telemetry intake has its own.
