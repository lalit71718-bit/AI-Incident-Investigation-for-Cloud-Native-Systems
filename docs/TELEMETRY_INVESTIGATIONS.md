# Investigating stored telemetry

Part of Stage 2.2 (accepted, built and verified locally, not deployed; [results](milestones/STAGE_2_2_IMPLEMENTATION.md)). The design is in [STAGE_2_2_DESIGN.md](STAGE_2_2_DESIGN.md).

**What works now:** AEGIS reads the telemetry of one incident, finds abnormal signals, shows who calls whom, looks for the root cause with fixed rules, builds the timeline with the end of the trouble, and saves everything as evidence that cannot be changed. The same data always gives the same answer. It never calls Gemini. Incidents with pasted text are investigated as before.
It also suggests related incidents; a person decides about them.
All of it is on the existing [Workbench page](#on-the-workbench-page).

**What is not proven yet:** the accuracy on real systems. Everything was tested with synthetic data only.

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
| `impact` | One line per service over all causes: its label, the cause it belongs to, the number of requests and the way to the cause |
| `timeline` | Events in order of time, the recovery, and what cannot be known |
| `dependencies` | Calls proven by traces. `seen by caller only` means that the target sent nothing itself |
| `missing` | Why no cause was named, and which data would help |

### Rules for grouping

The design left open when failing requests are one problem and when they are two. These rules were added in Step 3. The numbers are in `settings.py`; every example is also a test in `test_intelligence_scoring.py`.

| Rule | Value | Example |
|---|---|---|
| Two services fail in the **same requests** (`group_requests`, `group_overlap`) | At least 3 shared requests, and at least 10% of the smaller one | `a` and `b` each fail in 30 requests of their own. With 3 shared requests each has 33: 3 is less than 3.3, so there are two problems. With 4 shared requests each has 34: one problem |
| The fault of one lies **inside** the other (`group_explained`) | At least 50% | `order` fails 20 times, 10 of them because `payment` below it failed: one problem. It fails 21 times, 10 because of `payment`: two problems, because `order` also fails by itself |
| A service **above** two problems, like a common entry service, joins neither of them to the other | It belongs to the one it shares most requests with | `red` is slow and `blue` fails behind one `gateway`. The gateway also had 1 slow request of its own: still two problems. Until 28 December 2026 that one request joined them, and only the stronger cause was named |
| The traces show where failures **start** (`origin_minimum`) | At least 10% of the failed requests, or of the extra time | `order` starts 4 of 50 failed requests: it cannot be named as their cause, however many other signs it has. With 5 of 50 it can |

The same time, a similar name or a name in a log text never connects two services.

### Details that the design left open

| Question | Rule |
|---|---|
| How are log lines of windows with different lengths compared? | As lines per time |
| A single line about a crash or full memory | Reported as an observed fault. It gives the points for a fault of its own, but does not count as a kind of signal |
| A step counts as slow | Only when the response time of its service is abnormal; single slow steps are normal |
| Failures as often as before | Neither a new fault nor "no fault found": the answer is `insufficient evidence` with the numbers |

## Timeline and recovery

Every time is the time of a stored record. Only two events come from AEGIS itself and say so: the start of the incident that a person entered, and the moment the incident was created.

| Event | Time |
|---|---|
| First abnormal signal | The first record that was unusual. It can be before the reported start |
| Errors, slow requests, failed traces | The first and the last request |
| Error logs, CPU, memory and other metrics | The first unusual line or reading, and the first normal one after it |
| Health changes | The first reading with the new state, with the distance to the reading before it |
| Telemetry stops | The last record |
| Recovered | See below |

Records whose sender gave no usable time are listed under `undated` and never placed. At most 100 events are saved.

**A service has recovered** when, after its last bad request, at least 5 minutes and at least 10 good requests were seen, and the counters do not report more failures. The recovery time is the first good request after the last bad one. All troubled services must have recovered before the incident counts as recovered.

| Case | Answer |
|---|---|
| 10 good requests in exactly 5 minutes | Recovered |
| 9 good requests, or 4 minutes 59 seconds | Not shown, with what is missing |
| Trouble starts again | Counting starts again after it |
| One single failure long afterwards | Still recovered: a new fault also needs at least 3 failures |
| Reachable again, but no requests | Not shown: nobody knows whether it answers correctly |
| Only counters, no traces | Known to one reading interval; the answer says how exact it is |

"Not shown" does not mean "still broken". It means that the stored data does not prove the end.

### When the traces of a service stop

The timeline shows the last record, how many were expected, and what the callers recorded. It then lists what **cannot be established**: whether requests still reached the service, whether it failed or became slower, when it was normal again, and whether it caused the trouble of its callers. Missing data is never a proof of a fault.

If only the caller becomes slower, its own time seems to grow, because the step of the silent service is missing. The rules can then name the caller, at most with low confidence. Its `open` field says that the trouble may lie in the silent service. If the caller recorded its calls to the silent service, no cause is named.

## Saved evidence

One snapshot is saved for every run, in the same transaction as the investigation and its audit entry. All three are saved, or none.

| Content | Detail |
|---|---|
| Who and when | Company, incident, investigation, time windows, time of reading |
| Rules | Engine version, all settings with every weight and threshold, and their checksums |
| Originals (`evidence`) | Up to 150 records and traces that a statement names: record id, connection, time, time of arrival, trace ids, value, and the SHA-256 of what was received. Text is shortened to 500 characters, and secrets are hidden |
| Calculated values | Steps, trace patterns, calls, log patterns, readings and points, each with a formula in words and a SHA-256 over the ids of all records that were counted |
| Result | Exactly what was shown |

Every statement has a list `evidence` with ids such as `S4` (a calculated value) or `R12` (an original). Before saving, AEGIS checks that every id is in the snapshot. If one is missing, nothing is saved. When a snapshot would be too large, items that no statement names are left out first; `leftOut` counts them.

The database refuses to change, delete or empty snapshots, whichever program asks. The checksum is calculated again on every reading, and it is also in the audit log. **What this cannot prevent:** the owner of the database can switch the protection off.

A new run never replaces an earlier one. Each run keeps its own snapshot and decisions. If somebody decides on a page that shows an older run, AEGIS refuses and asks to load the newer one.

## Related incidents

After every saved run, AEGIS compares the incident with the 200 newest incidents of the same company, environment and kind of data that began within 90 days. It uses only the saved evidence of the newest run of each. **Likeness is no proof of a shared cause.**

| Relation | Type | Rule |
|---|---|---|
| Duplicate: probably one event, reported twice | `duplicate` | Same suspected service **and** same kind of failure, time windows overlap by at least half of the shorter one, **and** one failed or slow request or one error pattern in the common time |
| Shared cause: separate incidents with the same suspected cause | `similar` | Same suspected service and same kind of failure, but one of the other conditions is missing |
| Similar: separate incidents that look alike | `similar` | Same suspected service, another kind of failure, and at least 65 points |
| Unrelated | not saved | Everything else. It means that nothing was found, not that a connection is impossible |

| Likeness points | Up to |
|---|---|
| Same suspected service | 40 |
| Same kind of failure (errors, slow, memory, not reachable ...) | 25 |
| Shared error patterns of that service, as a share of all its patterns in both | 25 |
| Same affected services (direct and indirect), as a share of all in both | 10 |

| Example | Answer |
|---|---|
| Two people report the payment crash of 10:00, one with 10:00 to 11:00, one with 10:05 to 11:05 | Duplicate |
| `payment` crashes at 10:00, and again at 15:00 | Shared cause: separate incidents |
| `payment` crashes at 10:00. At 15:00 it is only slow, with the same error lines | Similar |
| `payment` and `mail` fail at the same time | Unrelated. The same time alone connects nothing |

**Details**

- Error lines count only when they are new in the incident or at least twice as frequent as before. Usual noise connects nothing.
- A snapshot holds only a few examples of many failed requests. Therefore one saved request is enough if it lies in both time windows and the other run read the telemetry at least 2 minutes after it.
- An incident is not compared when it has no telemetry investigation, no suspected cause, or a diagnosis that a person rejected or corrected. The answer says why.
- With several suspected causes, the best matching pair counts, and the others are listed as a difference.
- At most 5 open suggestions are shown, the strongest first, and of equally strong ones the closest in time. Three or more similar incidents within 30 days are shown as a repeated pattern. The number is the least one, because only the strongest are saved.

**People decide.** Owner, admin, manager and SRE can accept, reject or reopen; developers and auditors can only read.

| Situation | What happens |
|---|---|
| Accept or reject | Only the link changes. Both incidents get an entry in the audit log. Nothing is merged, closed or deleted, and no cause is confirmed |
| Two people decide at once, or the suggestion has changed since the page was opened | The second one is refused and must load it again |
| A new run | Updates open suggestions, and withdraws those that no longer hold. Never changes a decision |
| A pair that was rejected | Stays away. It comes back only as a duplicate after it was rejected as something weaker, with another suspected cause, or with at least 15 points more. This is written to the audit log |

The design said that a rejected pair is never suggested again. The rule for new evidence was added when Step 5 was approved.

| Address | Use | Permission |
|---|---|---|
| `GET /api/incidents/{id}/related` | Suggestions and decisions, with reasons, differences and the saved items behind them | Read |
| `GET /api/incidents/{id}/related/{other}` | Compare any two incidents of the company now. Saves nothing | Read |
| `POST /api/incidents/{id}/related/{other}` | `{"action": "accept", "revision": 1, "note": "..."}`; also `reject` and `reopen` | Owner, admin, manager, SRE |

The numbers are in `RELATED` in `settings.py`, with their own version. They are not part of the scoring and not of a snapshot. A comparison never changes a result; if it fails, the run is still saved.

**Limits:** incidents without a suspected cause are never connected, even when a person sees that they belong together, and people cannot add a link by hand. A long fault that is reported in two parts without a common time is called "shared cause", not "duplicate". Links are not chained: if A belongs to B and B to C, A and C are judged on their own. The rules were tested with synthetic data only.

## Confirming and acknowledging

| Action | Allowed when | Effect |
|---|---|---|
| Confirm | The newest run named this cause | Opens the approval of a dry run, as before |
| Enter the cause yourself | Always | The same, with the engineer's own cause |
| Acknowledge | The newest run observed this fault | A line in the audit log: "I have seen it". It confirms no cause and opens nothing |

## On the Workbench page

There is no second application. An incident of stored telemetry opens on the same page as every other one, with more sections. The page shows the newest **saved** run, so everybody in the company sees the same evidence.

| Section | Shows |
|---|---|
| Incidents | Choose or report an incident, start a run, the used storage with its warnings |
| Overview | Company, environment, severity, status, time, recovery, the telemetry that arrived per service, what is missing, all runs |
| Investigation | Four separate boxes: observed facts, suspected cause, confirmed by a person, acknowledged faults. Then every possible cause with its points, what speaks for and against it, and why the others are not named |
| Approvals | Confirm, correct, reject, acknowledge, as before |
| Service map | Proven calls; suspected cause, direct and indirect impact, separate problems, not known |
| Timeline | Events with the time of the telemetry, in UTC, and the distance from the reported start |
| Evidence | The checksum, and every saved item. An item leads to the original record and to the full trace |
| Related | Suggestions with reasons, accept, reject, reopen, and a comparison of any two incidents |

- Small labels such as `R1` open the saved evidence behind a sentence.
- **Severity** is what a person or the `severity` label of an alert reported. AEGIS never calculates it. Unknown is shown as "Not reported".
- **Status** is put together from the newest run and the decisions. AEGIS never says that an incident is solved.
- An earlier run can be opened from the history, only to read. Decisions belong to the newest run. If somebody started a newer one meanwhile, the server refuses the decision and the page offers the newest.
- If the checksum is wrong, the result is not shown and nothing can be confirmed.
- The buttons follow the role, but only the server decides. The browser check sends forbidden requests past the page and expects them to be refused.
- The browser check is in [`harness/browser`](../harness/browser/README.md).

## Use

`POST /api/incidents` takes two new optional fields, `telemetryScope` and `severity` (`critical`, `high`, `medium` or `low`). Without them, nothing changes.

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

The company is always the one of the signed-in session. There is no field for it. The intake form of the Workbench has these fields; its times are in your local time.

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

The used storage is shown on the Telemetry page (tab Health) and below the result of a telemetry investigation.

| Used by the company | What is shown |
|---|---|
| From 80% | A notice with the number of runs that still fit for certain |
| From 95% | A warning with the same number |
| No room for one more snapshot of 256 KB | "Full". New runs are refused before they start |

From 80% of the common storage, the log of the server has a line after every saved run. Companies see only that the server is full, never how much others use. In the tests a snapshot had about 60 to 120 KB, so 20 MB hold roughly 170 to 340 runs; at least 80 always fit.

AEGIS never deletes a saved snapshot. If the server dies, its incident is free again after 60 seconds.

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

## Migrations 010 and 011 and how to undo them

Migration 011 extends the table `incident_links`, which no earlier version has used. It can be removed alone with [`011_remove.sql`](../backend/migrations/rollback/011_remove.sql). Then only withdrawn suggestions, points and remembered rejections are lost.

Migration 010 only adds: four columns in `incidents` and the tables `investigation_snapshots`, `incident_links`, `run_leases` and `run_quota`. No existing row is changed.

**Normal way back: run the earlier version again.** Leave the tables; the earlier version ignores them. This was tested with the Stage 2.1 version.

Removing it by hand: create a backup, stop every server, and run [`010_remove.sql`](../backend/migrations/rollback/010_remove.sql). **This deletes all snapshots, incident links, limits, and the time and environment of incidents.** Incidents, investigations, decisions, the audit log and telemetry stay. A later start applies the migration again.

## Known limits

- A company with saved snapshots cannot be deleted with a single database command; its snapshots must be removed first, by hand.
- When AEGIS runs behind another server that does not pass on a closed page, the run ends normally instead of being stopped.
- The measurements were made on one computer next to the database. A distant database adds its travel time to each of the about 40 round trips of a run (about 47 before the queries were sent together).
- When the traces of a service stop completely, its caller can be named instead, with low confidence and a note about the silent service. See [above](#when-the-traces-of-a-service-stop).
- If trouble ends and starts again, the timeline shows only the last end.
- The end of the trouble is searched only inside the time window of the incident. Leave room of at least 5 minutes after it.
- The outcome of a called service is only known if the caller names a known service or a database. Other addresses are not invented as services.
