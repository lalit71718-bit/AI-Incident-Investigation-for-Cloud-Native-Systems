# Investigating stored telemetry

Part of Stage 2.2 (in development, not deployed). The design is in [STAGE_2_2_DESIGN.md](STAGE_2_2_DESIGN.md).

**What works now:** AEGIS reads the telemetry of one incident, says what is there and what is missing, and saves this as evidence.
**What does not exist yet:** the search for a cause. A run of stored telemetry always answers "Not enough evidence" with the note that no cause was searched. It never calls Gemini. Incidents with pasted text are investigated as before.

## Use

`POST /api/incidents` takes a new optional field. Without it, nothing changes.

```json
{"title": "Orders fail", "alerts": "orders: many errors",
 "telemetryScope": {"start": "2026-01-31T10:00:00Z", "end": "2026-01-31T10:30:00Z", "environment": "staging", "source": "live"}}
```

| Field | Rule |
|---|---|
| `start` | Required, with a time zone, not in the future |
| `end` | Optional. Empty means: still going on, read until now. The incident lasts 1 minute to 6 hours |
| `environment` | Exactly one |
| `source` | Exactly one: `live`, `synthetic` or `historical`. They are never mixed |

The company is always the one of the signed-in session. There is no field for it. The intake form on the website does not have these fields yet.

| Address | Use | Permission |
|---|---|---|
| `POST /api/investigate` | Start a run, as before | Investigate |
| `GET /api/incidents/{id}/runs` | The newest 100 runs of an incident | Read |
| `GET /api/incidents/{id}/runs/{run}` | One run, its saved evidence, and how many records arrived later | Read |
| `GET /api/telemetry/snapshots` | The storage used by your company | Read |

## Limits

| Limit | Value | Setting |
|---|---|---|
| Runs of one incident at the same time | 1, on all servers together | fixed |
| Runs per company | 30 in any 60 minutes, on all servers together | fixed |
| Runs at the same time in one server | 1, up to 4 wait for at most 10 seconds | fixed |
| One query, all reading, whole run | 5, 15 and 30 seconds | fixed |
| Result rows of one run | 50,000, then the run stops | fixed |
| One snapshot | 256 KB | fixed |
| Snapshots per company | 20 MB | `AEGIS_SNAPSHOT_MAX_MB` |
| Snapshots of all companies together | 40 MB | `AEGIS_SNAPSHOT_TOTAL_MB` |

A full store refuses new runs before they start. AEGIS never deletes a saved snapshot. If the server dies, its incident is free again after 60 seconds.

| Code in the answer | Meaning |
|---|---|
| `invalid_scope` | The time, environment or kind of data is not clear |
| `already_running` | This incident is already being investigated |
| `hourly_limit` | 30 runs were started in the last 60 minutes; the answer says when the next one is possible |
| `busy` | This server is working on another run |
| `telemetry_expired` | The incident is older than the stored telemetry |
| `too_much_data`, `too_slow` | Choose a shorter time window |
| `snapshot_storage_full` | No room for new evidence |
| `lease_lost` | The run took too long and was replaced; nothing was saved |
| `storage_unavailable` | The database did not answer. If the connection was lost at the very last moment, look at the list of runs first |

## Migration 010 and how to undo it

The migration only adds: four columns in `incidents` and the tables `investigation_snapshots`, `incident_links`, `run_leases` and `run_quota`. No existing row is changed.

**Normal way back: run the earlier version again.** Leave the tables; the earlier version ignores them. This was tested with the Stage 2.1 version.

Removing it by hand: create a backup, stop every server, and run [`010_remove.sql`](../backend/migrations/rollback/010_remove.sql). **This deletes all snapshots, incident links, limits, and the time and environment of incidents.** Incidents, investigations, decisions, the audit log and telemetry stay. A later start applies the migration again.

## Known limits

- A company with saved snapshots cannot be deleted with a single database command; its snapshots must be removed first, by hand.
- When AEGIS runs behind another server that does not pass on a closed page, the run ends normally instead of being stopped.
- The measurements were made on one computer next to the database. A distant database adds its travel time to each of the about 25 round trips.
