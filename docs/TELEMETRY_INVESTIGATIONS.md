# Investigating stored telemetry

Part of Stage 2.2 (in development, not deployed). The design is in [STAGE_2_2_DESIGN.md](STAGE_2_2_DESIGN.md).

**What works now:** AEGIS reads the telemetry of one incident, finds abnormal signals, shows who calls whom, looks for the root cause with fixed rules, and saves everything as evidence. The same data always gives the same answer. It never calls Gemini. Incidents with pasted text are investigated as before.
**What does not exist yet:** the timeline, recovery times, related incidents and the new pages. Everything was tested with synthetic data only; the accuracy on real systems is not known.

## Answers

| Answer | Meaning |
|---|---|
| Suspected cause | A hypothesis: enough points, an effect on requests, and enough kinds of data. Only a person can confirm it |
| Insufficient evidence | The cause stays open. What was observed is shown, with the missing condition and the data that would help |
| No fault found | Enough requests and nothing abnormal. Not a proof that everything is healthy |

The rules are in [section 4 of the design](STAGE_2_2_DESIGN.md#4-root-cause-scoring). All numbers are in [`settings.py`](../backend/app/intelligence/settings.py) with a version, and a copy is in every snapshot. Confidence is a word with reasons, never a probability.

| Part of the result (`analysis`) | Content |
|---|---|
| `observed` | Every abnormal signal, also a single one, with its records |
| `problems` | Failed or slow requests that belong together: causes, up to 10 candidates with all points, what speaks for and against each one, and what could not be judged |
| `problems[].causes[].impact` | For every other service: `direct`, `indirect`, `possibly affected`, `separate problem`, `no observed fault` or `not known`, with the number of proving requests |
| `dependencies` | Calls proven by traces. `seen by caller only` means that the target sent nothing itself |
| `missing` | Why no cause was named, and which data would help |

### Details that the design left open

| Question | Rule |
|---|---|
| When do two origins belong to one problem? | At least half of the trouble of one contains the trouble of the other, or both fail (or are slow) in the same requests: at least 3, and a tenth of the smaller one |
| When do the traces "show where failures start"? | At least 10% of the failed requests, or of the extra time, start in the named service |
| How are log lines of windows with different lengths compared? | As lines per time |
| A single line about a crash or full memory | Reported as an observed fault. It gives the points for a fault of its own, but does not count as a kind of signal |
| A step counts as slow | Only when the response time of its service is abnormal; single slow steps are normal |
| Failures as often as before | Neither a new fault nor "no fault found": the answer is `insufficient evidence` with the numbers |

## Confirming and acknowledging

| Action | Allowed when | Effect |
|---|---|---|
| Confirm | The newest run named this cause | Opens the approval of a dry run, as before |
| Enter the cause yourself | Always | The same, with the engineer's own cause |
| Acknowledge | The newest run observed this fault | A line in the audit log: "I have seen it". It confirms no cause and opens nothing |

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
- The measurements were made on one computer next to the database. A distant database adds its travel time to each of the about 31 round trips of a run (about 47 before the queries were sent together).
- When the traces of a service stop completely and its callers only become slower, no cause is named: there is no normal time to compare with.
- The outcome of a called service is only known if the caller names a known service or a database. Other addresses are not invented as services.
