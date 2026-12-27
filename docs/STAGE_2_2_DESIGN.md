# AEGIS Stage 2.2: Investigation Intelligence

Technical design, final version (3), for approval. Team 404BRAIN, 27 December 2026. Nothing in this design is built yet.

> **Goal.** When an incident happens, AEGIS reads the stored logs, metrics and traces, names the suspected cause, shows which services are affected, and links every statement to its evidence.
>
> **Status.** Direction, architecture and the four decisions of version 1 are approved. Version 2 added your ten requirements. This final version adds your five clarifications and closes the four open decisions. Step 0 starts only after your explicit approval.

## Where to find your ten requirements

| Requirement                 | Section | Requirement                      | Section |
|-----------------------------|---------|----------------------------------|---------|
| 1\. Telemetry retrieval     | 3       | 6\. Benchmark                    | 10      |
| 2\. Root-cause scoring      | 4       | 7\. Test shop                    | 11      |
| 3\. Evidence integrity      | 5       | 8\. Recovery correction          | 12      |
| 4\. Dependencies and impact | 6       | 9\. API and database             | 8       |
| 5\. Related incidents       | 7       | 10\. Performance and reliability | 9       |

| Clarification                 | Section | Clarification                    | Section |
|-------------------------------|---------|----------------------------------|---------|
| A. Trace sampling and scoring | 3 and 4 | D. Limits across several servers | 9       |
| B. Single-signal evidence     | 4       | E. Independent unseen variants   | 10      |
| C. Snapshot capacity          | 5       |                                  |         |

List of changes: section 15. Decisions: section 16. Acceptance checklist: section 17.

## 1. Boundaries

| Item                     | Rule                                                                                                                              |
|--------------------------|-----------------------------------------------------------------------------------------------------------------------------------|
| Branch                   | Only `claude/inspiring-bell-fq1dtu`. No push, no deployment, no Vercel, Render or Neon change                                     |
| Stage 2.1 milestone      | Commit `749cb87` stays as it is; new commits go on top. Checked again for this version                                            |
| Gemini                   | Telemetry investigations never call it, also where a key exists. A test proves this                                               |
| Remediation              | None. The rules for human approval stay unchanged                                                                                 |
| Roadmap                  | The six stages stay unchanged. Stage 2.3 is not started                                                                           |
| Decisions from version 1 | No Gemini; fault switches only in `lab/`; recovery fix as its own commit; no automatic incidents and no webhook for every company |

![Figure 1. The gap today, and what this stage connects. There stays one investigation system.](assets/stage-2-2/figure-01.svg)

*Figure 1. The gap today, and what this stage connects. There stays one investigation system.*

## 2. Architecture

"Run Investigation" stays the only entrance. It uses the new engine when an incident has a telemetry scope, and today's rules when it holds pasted text. The engine is a new package, `backend/app/intelligence/`.

![Figure 2. The investigation engine. Each numbered part is one file and can be tested alone.](assets/stage-2-2/figure-02.svg)

*Figure 2. The investigation engine. Each numbered part is one file and can be tested alone.*

- **Only part 1 reads telemetry.** Parts 3 to 8 receive its result as a value that cannot be changed. They have no database access; a test checks their imports.
- The parts are plain calculations: the same input always gives the same output. They use no clock and no random numbers.
- Comparing incidents (section 7) reads only saved snapshots, never telemetry.

## 3. Telemetry retrieval

### Scope

| Field                         | Rule                                                                                                       |
|-------------------------------|------------------------------------------------------------------------------------------------------------|
| Company                       | Taken from the signed-in session after the membership check. Never from the request body or from telemetry |
| Environment                   | Exactly one, required                                                                                      |
| Kind of data                  | Exactly one: live, synthetic or historical. They are never mixed                                           |
| Start and end                 | Stored in UTC. Start is required. Without an end, the reading time is used                                 |
| Service named in the incident | Shown, but not used as a filter, because the cause is often another service                                |

![Figure 3. The time windows. The lead-in catches faults that began before somebody noticed them. Data arriving after the reading time is not used.](assets/stage-2-2/figure-03.svg)

*Figure 3. The time windows. The lead-in catches faults that began before somebody noticed them. Data arriving after the reading time is not used.*

| Window          | Rule                                                                                                               |
|-----------------|--------------------------------------------------------------------------------------------------------------------|
| Incident window | 1 minute to 6 hours; a longer one is refused with a message                                                        |
| Lead-in         | 10 minutes before the start. Searched for the first signal and shown on the timeline                               |
| Earlier window  | As long as the incident window, at least 15 minutes, directly before the lead-in. The normal values come from here |

### Missing, late and incomplete data

| Case                                                       | What AEGIS does                                                                                                              |
|------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------|
| Data arrives late                                          | Each run reads one fixed state of the database. Records stored later are not used. The page counts them and offers a new run |
| The window ended less than 2 minutes ago, or is still open | The result is marked **preliminary**                                                                                         |
| A service or kind of signal is missing                     | Marked "missing". Never read as healthy and never as a fault                                                                 |
| Gaps                                                       | More than three missing readings in a row are marked "gap"; nothing is filled in                                             |
| Data older than the 7-day limit                            | Marked "no longer stored". If the incident window itself is gone, the run stops with this reason                             |
| Clock problems recorded at intake                          | The record stays usable, but does not count for "who was first"                                                              |
| A limit was reached                                        | Marked "shortened", with the numbers; confidence at most medium                                                              |

### Limits for one run

| Data                                             | Limit                                                      | Choice when there is more                                                                             |
|--------------------------------------------------|------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| Services                                         | 100                                                        | Most signals first                                                                                    |
| Traces opened in detail                          | 200, with at most 500 spans each                           | Up to 100 failed, 50 slow, 50 normal; fixed order, never random. **Only for display and as examples** |
| Counts, shares, connections, impact              | All stored spans of the window, calculated in the database | Never shortened. Too slow means: the run stops                                                        |
| Error log lines                                  | 2,000, plus exact counts                                   | Newest and oldest halves                                                                              |
| Metric points                                    | 20,000 in 500 series                                       | Known metrics first                                                                                   |
| Result rows sent from the database to the engine | 50,000                                                     | The run stops with a clear message                                                                    |

### All traces, not a sample

![Figure 4. All stored traces give the numbers. Opened traces only illustrate them.](assets/stage-2-2/figure-04.svg)

*Figure 4. All stored traces give the numbers. Opened traces only illustrate them.*

- **Every number in the scoring comes from all stored traces of the window.** The 200 opened traces never enter a calculation.
- There is no fallback to the sample. If the full calculation does not finish in time, the run stops without a result.
- The page reports the coverage, for example: "Calculated from all 1,840 failed or slow requests. 150 of them were opened in detail as examples."
- **What AEGIS cannot see:** a company may already drop traces before sending them. Where request counters exist, AEGIS compares them with the stored requests. Below 80%, confidence is at most medium, and the page says "traces cover about 40% of the requests". Without counters it says "coverage not known".
- Because senders often keep failed traces and drop good ones, error rates come from the request counters where they exist, otherwise from the stored requests. The source is named.

### Normalized output

Every part receives the same object, `EvidenceSet`:

| Content                               | Form                                                                                                                |
|---------------------------------------|---------------------------------------------------------------------------------------------------------------------|
| Scope and reading time                | Company, environment, kind of data, three windows, all in UTC                                                       |
| Requests, for each service and minute | Number, server errors, client errors, p50 and p95 time in milliseconds                                              |
| Metrics                               | Known names only, in base units: CPU cores, memory share, health, connections. Unknown names are listed, not judged |
| Traces                                | Spans with parent, kind, status, total time and own time                                                            |
| Logs                                  | Error lines grouped by pattern (numbers and IDs replaced), with number, first and last time                         |
| Coverage                              | For each service and signal: present, missing, gap, shortened or no longer stored                                   |
| References                            | Every value knows the record IDs it comes from                                                                      |

## 4. Root-cause scoring

### Step 1: is a signal abnormal?

"Earlier" means the earlier window. Both a minimum amount and a minimum change are needed.

| Signal              | Abnormal when                                                                                                                  |
|---------------------|--------------------------------------------------------------------------------------------------------------------------------|
| Server errors       | At least 10 requests and 3 failures, and the share is at least 2 percentage points above earlier and at least twice as high    |
| Response time (p95) | At least 10 requests, and 1.5 times and 100 ms above earlier, or 5 times and 50 ms above earlier (the rule AEGIS already uses) |
| CPU                 | At least 3 readings, twice the earlier value and at least 0.25 cores more                                                      |
| Memory              | At least 95% of the limit, or at least 85% and 10 points above earlier, in 2 of 3 readings                                     |
| Health              | `up` is 0 in two readings in a row                                                                                             |
| Database            | At least 3 failed or abnormally slow database calls, or 90% of the connections in use                                          |
| Error logs          | At least 3 lines of one pattern and at least twice as many as earlier                                                          |
| Client errors (4xx) | Shown apart. They never count as a fault by themselves                                                                         |

Each abnormal signal is reported by itself, **also when it is the only one**. Whether it leads to a cause is a separate question, answered in step 4.

### Step 2: points for each candidate

score = O + F + K + T + C − E − N − L   (limited to 0 to 100)

|     | Evidence                                                                                                                                                              | Points             |
|-----|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------|--------------------|
| O   | **Origin.** Share of failed requests whose deepest failed step is here. For slow requests: share of the extra time spent in the service itself. The larger one counts | 35 × share         |
| F   | **Fault of its own.** The strongest one counts: not reachable 25; memory, CPU or database exhausted or failing 20; crash or critical error in the log 15              | 0 to 25            |
| K   | **Kinds of abnormal signal** on it: errors, time, logs, CPU, memory, health, database                                                                                 | 5 each, at most 15 |
| T   | **First.** Its signals began before all others 10; at the same time as another 5. "Same time" means within one reading interval, at least 10 seconds                  | 0, 5 or 10         |
| C   | **Coverage.** Share of all failed or slow requests that pass through it                                                                                               | 15 × share         |
| E   | **Explained by another.** Share of its failed or slow steps in which a service it calls failed or was slow                                                            | − 30 × share       |
| N   | **No sign.** It sent enough data, but shows nothing abnormal                                                                                                          | − 15               |
| L   | **Later.** Its signals began after those of a service it calls                                                                                                        | − 10               |

### How the shares are calculated

The database calculates all shares over every stored trace of the window. The unit is one request, which is one trace.

| Share                     | Exact calculation                                                                                                                                                                                                                                           |
|---------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Failed request            | A trace with at least one failed step. Client errors (4xx) do not count                                                                                                                                                                                     |
| Origin, for errors        | A failed step without a failed step below it is an origin. Each failed request counts as 1. With several origins it is divided equally between their services. The share is the sum for the service, divided by all failed requests                         |
| Origin, for slow requests | Own time is the time of a step minus the time covered by the steps below it; steps running side by side count once. Extra time is own time minus the normal own time. The share is the extra time of the service, divided by the extra time of all services |
| Coverage (*C*)            | Failed or slow requests that contain the service, divided by all failed or slow requests                                                                                                                                                                    |
| Explained (*E*)           | Failed or slow steps of the service with a failed or slow step of another service below, divided by all its failed or slow steps                                                                                                                            |
| Incomplete traces         | Counted and shown. A step whose parent is missing keeps its own data, but proves no connection                                                                                                                                                              |

**Prototype measurement** in a throwaway PostgreSQL 16 database with 100,000 invented spans, the most a company can store: origin share 0.35 seconds when every request fails, coverage 0.06 seconds, own time 0.37 seconds. The results matched the known answers, including a stopped service and requests with two origins. The origin query needs one planner setting for this query (no nested loops); a first form without it took 2.1 seconds with only 5% failures. The free Neon plan is slower and is not measured yet.

- **Separate faults:** failures without a common service in trouble are scored in separate groups and shown as separate problems.
- **Silent target:** if a service or database sends nothing itself, but the caller recorded a failed call to it, that failure counts for the target, not for the caller. This is how a stopped service or database can be named.
- **Missing signals:** give no points and take none. The rest is not scaled up to hide the gap. The page lists how many points could not be judged. *N* is not used for a service that sent no data.
- **Minimum:** fewer than 35 points is never named as a cause. Points alone are not enough either; see step 4.

### Example

Invented numbers: payment crashes for some cards. Errors appear in payment, order and gateway within the same 10 seconds.

| Service           | O   | F   | K   | T   | C   | E   | N   | L   | Score  |
|-------------------|-----|-----|-----|-----|-----|-----|-----|-----|--------|
| payment-service   | 35  | 15  | 10  | 5   | 15  | 0   | 0   | 0   | **80** |
| order-service     | 0   | 0   | 10  | 5   | 15  | −30 | 0   | 0   | **0**  |
| api-gateway       | 0   | 0   | 5   | 5   | 15  | −30 | 0   | 0   | **0**  |
| inventory-service | 0   | 0   | 0   | 0   | 15  | 0   | −15 | 0   | **0**  |

Passing through a service (*C*) is weak evidence: every order passes through the gateway. It cannot reach the minimum alone.

### Step 3: order and ties

Candidates are ordered by score, then origin share, then earliest signal, then number of signal kinds. The name decides last, only to keep the order stable. **Fewer than 10 points apart counts as a tie:** both are shown as possible causes, and the confidence is low.

### Step 4: which answer

Every result answers two questions separately: **what was observed**, and **what caused it**.

![Figure 5. The possible answers. What was observed is always shown, also when the cause stays open.](assets/stage-2-2/figure-05.svg)

*Figure 5. The possible answers. What was observed is always shown, also when the cause stays open.*

| Level                 | Meaning                                                                        | Example                                                                        |
|-----------------------|--------------------------------------------------------------------------------|--------------------------------------------------------------------------------|
| Observed fault        | A record says it directly: not reachable, crash, out of memory, failed request | "payment-service was not reachable from 10:02 to 10:05"                        |
| Observed anomaly      | A value is clearly different from before. One kind of signal is enough         | "CPU of order-service rose from 0.1 to 0.5 cores at 10:02"                     |
| Suspected cause       | All conditions below are met. Still a hypothesis                               | "Failures probably start in payment-service. Confidence: medium"               |
| Insufficient evidence | For the cause only. Observed faults and anomalies stay visible                 | "Cause: `Insufficient evidence`. No failed or slow request is connected to it" |
| No fault found        | Enough data and nothing abnormal. Does not prove a healthy system              | "No fault found in 1,200 requests"                                             |
| Confirmed             | Only a person can do this                                                      | "Confirmed by an engineer"                                                     |

### A suspected cause needs all three

1.  At least 35 points.
2.  An effect on requests: abnormal errors or abnormal response time.
3.  Support from two kinds of data (logs, metrics, traces), or from traces alone if they show where the failures start. Traces alone give low confidence.

| What the data shows                                      | Observed      | Cause                                                             |
|----------------------------------------------------------|---------------|-------------------------------------------------------------------|
| High CPU or memory in metrics, requests normal           | Anomaly       | `Insufficient evidence`                                           |
| High CPU and slow requests, metrics only                 | Two anomalies | `Insufficient evidence`, because nothing shows a connection       |
| High CPU, and traces show the extra time in that service | Two anomalies | Suspected cause                                                   |
| Service not reachable, nobody called it                  | Fault         | `Insufficient evidence`: why it stopped is not known              |
| Service not reachable, and calls to it fail              | Fault         | Suspected cause of the failed requests. Why it stopped stays open |
| Fewer than 10 requests, nothing abnormal                 | Nothing       | `Insufficient evidence`                                           |

> **Nothing is invented to fill a gap.** Without a suspected cause, the page shows what was observed, which condition is missing, and which data would help. The existing button for an engineer to enter their own cause stays.

### Step 5: confidence

A word, with its reasons. It starts from the score and can only go down:

| Rule                                                                                     | Confidence           |
|------------------------------------------------------------------------------------------|----------------------|
| 70 points or more / 50 to 69 / 35 to 49                                                  | High / Medium / Low  |
| Next candidate less than 20 points behind / less than 10                                 | At most medium / low |
| Evidence from traces alone                                                               | At most low          |
| No usable earlier window, or it already shows the fault                                  | At most medium       |
| No traces, or more than half of them incomplete                                          | At most low          |
| More than 20% of the traces incomplete, or stored requests below 80% of the counted ones | At most medium       |
| Suspected service sent no data of its own                                                | At most medium       |
| Data shortened, or result preliminary                                                    | At most medium       |

> **Not a probability.** AEGIS never shows confidence as a percentage. Points appear only in the details, as "points", next to this sentence: "This shows how well the evidence fits. It is not the chance of being right."

All numbers in this section are starting values. They live in one settings file with a version. They may change only while the known scenarios are developed, and are frozen before the unseen variants are opened.

## 5. Evidence integrity

![Figure 6. From stored record to evidence snapshot.](assets/stage-2-2/figure-06.svg)

*Figure 6. From stored record to evidence snapshot.*

Each telemetry run saves exactly one snapshot, in the same transaction as the investigation and the audit entry. Either all three exist or none.

| Part             | Content                                                                                                                                                                                  |
|------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Run              | Investigation ID, incident ID, company, reading time, windows, environment, kind of data                                                                                                 |
| Engine           | Engine version, the complete scoring settings and their checksum                                                                                                                         |
| Evidence item    | Original record ID, connection ID, kind, service, original time, arrival time, trace ID, span ID, parent span ID, value or shortened text, known issues, checksum of the original record |
| Calculated value | Formula name and settings, result, number of requests and records counted, up to 20 example record IDs, and a checksum over the list of all record IDs used                              |
| Result           | Candidates with all points, dependencies, impact, timeline, missing evidence, answer                                                                                                     |
| Checksum         | SHA-256 over the whole snapshot; checked each time it is read                                                                                                                            |

### Protection

| Topic              | Rule                                                                                                                                                                                      |
|--------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| No changes         | A database trigger refuses changes and deletion. A new run makes a new snapshot; earlier ones stay. An incident with snapshots cannot be deleted either; AEGIS has no such function today |
| Redaction          | Records are already redacted at intake. The current rules run again before saving. Only listed fields are copied, never the raw record or a stack trace                                   |
| Company separation | The company is part of the key that ties snapshot, investigation and incident together, so the database itself refuses a mix. Reading always filters by company                           |
| Citations          | Every cited ID must be in the snapshot, or the statement is not saved. If the original record still exists, the page links to it                                                          |
| Browser output     | Shown as text, never as HTML                                                                                                                                                              |

### Size limits

| Limit                        | Value          | When reached                                                        |
|------------------------------|----------------|---------------------------------------------------------------------|
| Evidence items for one run   | 150            | The strongest for each statement stay; the number left out is shown |
| Text of one item             | 500 characters | Shortened and marked                                                |
| One snapshot                 | 256 KB         | The run fails with a clear message; nothing is cut silently         |
| All snapshots of one company | 20 MB          | New telemetry runs are refused                                      |
| All companies together       | 40 MB          | New telemetry runs are refused                                      |

### Storage use and a full store

| Topic                | Rule                                                                                                                                                                                                                            |
|----------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| How it is measured   | Bytes of the complete saved text of a snapshot, before compression. 20 MB is room for at least 80 snapshots of the largest size                                                                                                 |
| Where it is shown    | Telemetry page and result page: used and allowed space, number of snapshots, and "room for at least N more runs"                                                                                                                |
| Warnings             | From 80%: notice. From 95%: strong warning. Full: clear message                                                                                                                                                                 |
| Who sees what        | A company sees only its own numbers. If the common limit is reached, it reads "The storage of this AEGIS server is full", without numbers of others. The server log holds the total for the operator, without telemetry content |
| Before a run         | If less than 256 KB is free, the run does not start. It costs no hourly run                                                                                                                                                     |
| While saving         | The limits are checked again. Saves happen one after another across all servers, so two runs cannot both take the last space                                                                                                    |
| When full            | Refused with code `snapshot_storage_full` and an audit entry. No result is saved or shown as saved                                                                                                                              |
| What goes on working | All earlier runs, decisions, incidents, telemetry intake and investigations of pasted text                                                                                                                                      |

> **AEGIS never deletes, shortens or overwrites an old snapshot to make room.** In this stage only the operator can raise the limit, after your approval.

**Required before production:** a policy for keeping and deleting snapshots. It must decide how long they are kept, who may delete them, how a customer request for deletion is handled, whether they can be exported first, how deletion appears in the audit log, and what happens to backups. This is recorded as open work for Stage 4 and is not built now.

**Repeating a run:** while the telemetry is stored, a run can be repeated completely. After the 7 days, the points can still be recalculated from the saved values, but the values themselves cannot be counted again.

A checksum shows accidental or careless changes. It does not protect against somebody with full access to the database.

## 6. Dependencies and impact

![Figure 7. Kinds of dependency and impact. An invented example; mail-relay and report-job are not part of the test shop.](assets/stage-2-2/figure-07.svg)

*Figure 7. Kinds of dependency and impact. An invented example; mail-relay and report-job are not part of the test shop.*

### Dependencies

| Kind                | Rule                                                                                                                                       |
|---------------------|--------------------------------------------------------------------------------------------------------------------------------------------|
| Observed            | A span of one service is the parent of a span of another, in the same trace. Both sides sent data                                          |
| Seen by caller only | A client span names its target (a service name known in this environment, or a database system), but the target sent nothing. Shown dashed |
| Incomplete trace    | A parent span is missing. No line is drawn; the trace is counted as incomplete                                                             |
| Not known           | No trace shows a connection. This does **not** mean that there is none                                                                     |

> **Timing alone never creates a dependency.** Two services failing in the same minute are not connected by that. Names in log text do not create one either.

### Impact

| Label             | Rule                                                                                                                                          |
|-------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|
| Direct impact     | The service calls the suspected cause, and its failed or slow step contains the failed or slow step of the cause, in at least 3 shared traces |
| Indirect impact   | The same, through a chain of services inside the same traces. The chain is shown                                                              |
| Possibly affected | It has abnormal signals and an observed path to the cause, but fewer than 3 shared traces                                                     |
| Separate problem  | It has abnormal signals, but no path to the cause                                                                                             |
| No observed fault | Enough data and nothing abnormal. Not the same as "healthy"                                                                                   |
| Not known         | Too little data to say anything                                                                                                               |

Each impact label shows how many traces prove it, with links. Wording on the page: "calls", "called by" and "affected". "Upstream" and "downstream" are avoided, because people use them in both directions.

## 7. Related incidents

![Figure 8. Life of a suggestion. A rejected pair is never suggested again; a person can reopen it.](assets/stage-2-2/figure-08.svg)

*Figure 8. Life of a suggestion. A rejected pair is never suggested again; a person can reopen it.*

|         | Duplicate                                                                          | Similar                                                                                                   |
|---------|------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| Meaning | The same event, reported twice                                                     | Another event with the same pattern                                                                       |
| Time    | Windows overlap by at least half of the shorter one                                | Any time in the last 90 days                                                                              |
| Cause   | Same suspected service **and** same kind of failure                                | At least 65 of 100 likeness points                                                                        |
| Proof   | **And** at least one shared failed trace, or the same error pattern in the overlap | Same service 40, same kind of failure 25, shared error patterns up to 25, same affected services up to 10 |

- Both incidents must have a suspected cause, and the same company, environment and kind of data. Otherwise nothing is suggested.
- **Reasons:** each suggestion lists what is the same, what is different, and links to both incidents.
- **One suggestion for a pair:** the database allows one row for two incidents, in either order. "Duplicate" comes before "similar". A new run updates an open suggestion, never a decided one.
- **A person decides:** accept, reject or reopen, written to the audit log. Accepting only links the two. Nothing is merged, closed or deleted.
- **Less noise:** at most 5 suggestions for one incident, the strongest first. Repeated log lines appear once with their number. Three or more accepted or suggested similar incidents in 30 days are shown as a repeated pattern.
- Compared are the 200 newest incidents, using saved snapshots only.

## 8. Database and API

![Figure 9. Migration 010. Pink with "+" is new. No existing column is changed or removed.](assets/stage-2-2/figure-09.svg)

*Figure 9. Migration 010. Pink with "+" is new. No existing column is changed or removed.*

### Migration 010

| Topic                  | Design                                                                                                                                                |
|------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------|
| Incidents              | Four new columns that may be empty: start, end, environment, kind of data. All are filled or all are empty, except the end. Samples stay without them |
| New tables for results | `investigation_snapshots` and `incident_links`. Their keys include the company                                                                        |
| New tables for limits  | `run_leases` (which incident is being investigated) and `run_quota` (starts in the last hour, one row for each company). They hold no telemetry       |
| Upgrade                | One transaction: if it fails, nothing of it stays. No existing data is rewritten                                                                      |
| PostgreSQL             | Upgrade, rollback and a second upgrade are tested on 16 and 18.7, on an empty database and on one with Stage 2.1 data                                 |

### Going back

| Way                                                         | Effect                                                                                                                                                                                                            |
|-------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Normal: run the earlier version again, leave the tables** | Tested in step 2. The earlier version ignores the new columns and tables. Old investigations stay readable. A telemetry incident shows "no telemetry collected" there, because that version cannot read it        |
| Remove migration 010                                        | Only by hand, after a backup. **Deletes all snapshots, incident links, run limits, and the time and environment of incidents.** The incidents themselves, investigations, decisions, audit log and telemetry stay |
| Upgrade again afterwards                                    | Works. The deleted data does not come back, except from the backup                                                                                                                                                |

### Compatibility and history

- All old fields of requests and answers stay. Pasted incidents behave as before; the existing tests must pass unchanged.
- Each run adds a new investigation. No run, decision or audit entry is overwritten. The page can open every earlier run.
- A decision stays tied to the run it was made for. A new run needs a new confirmation, as today.

### Who may do what

The server checks every row: signed in, member of the company, role. Another company's ID gives the same "not found" as an invented one.

| Address                                 | Purpose                              | Permission                         |
|-----------------------------------------|--------------------------------------|------------------------------------|
| `GET /api/investigate`                  | List of incidents (exists)           | Read: all roles                    |
| `POST /api/investigate`                 | Start a run (exists)                 | Investigate: all except auditor    |
| `POST /api/incidents`                   | Create; new optional telemetry scope | Submit: all except auditor         |
| `GET /api/incidents/{id}/runs`          | New: all runs of one incident        | Read                               |
| `GET /api/incidents/{id}/runs/{run}`    | New: one run with its snapshot       | Read                               |
| `GET /api/telemetry/snapshots`          | New: own storage use                 | Read                               |
| `GET /api/incidents/{id}/links`         | New: suggestions with reasons        | Read                               |
| `POST /api/incidents/{id}/links/{link}` | New: accept, reject, reopen          | Review: owner, admin, manager, SRE |

The four new addresses under `/api/incidents` need an entry in `next.config.ts`. No address changes or deletes a snapshot. `POST` bodies cannot name a company.

## 9. Performance and reliability

### Time and memory

| Topic                | Limit                                                                                    |
|----------------------|------------------------------------------------------------------------------------------|
| Limits on runs       | See the next table                                                                       |
| One database query   | 5 seconds                                                                                |
| Reading, all queries | 15 seconds, in one read-only transaction, so all parts see the same state                |
| Whole run            | 30 seconds, checked between the parts                                                    |
| Extra memory         | At most 120 MB, measured in the 512 MB container while telemetry arrives                 |
| Target               | 95% of the runs under 10 seconds with a full company (100,000 records), measured locally |

### Limits across several servers

![Figure 10. Two servers share one set of limits. The path on the right is a run that was accepted.](assets/stage-2-2/figure-10.svg)

*Figure 10. Two servers share one set of limits. The path on the right is a run that was accepted.*

| Limit                                                                | Enforced by                                                                                          | When reached                                           |
|----------------------------------------------------------------------|------------------------------------------------------------------------------------------------------|--------------------------------------------------------|
| **One run for each incident**, all servers together                  | A lease row in the shared database                                                                   | At once: "This incident is already being investigated" |
| **30 runs in any 60 minutes for each company**, all servers together | One row for each company in the shared database, with the start times                                | Refused, with the time of the next possible run        |
| One telemetry run in each server process                             | Memory of that process. It protects only the memory of that server, so it does not need to be shared | Waits up to 10 seconds, then "busy, try again"         |
| Requests of one visitor                                              | The existing limit, unchanged. An extra protection only                                              | As today                                               |

- **Atomic:** the lease and the hourly count are taken in one transaction, each with a single database command that checks and writes together. Either both succeed or neither.
- **One clock:** only the clock of the database counts, never that of a server.
- **What counts:** every started telemetry run, also one that fails later. A refused run does not count. The 60 minutes move along; they do not restart at the full hour.
- **Release:** the lease is given back after success, error, time limit or a closed browser. If a server dies, the lease ends by itself after 60 seconds; a run may last only 30.
- **Late run:** each lease has a random token. Saving checks the token in the same transaction. A run that lost its lease cannot save anything, and nobody can release the lease of another run.
- **No open connection is held** while a run calculates. This also works behind the connection pooling of Neon.
- If the shared database cannot be asked, the run does not start. There is no fallback to local counting.

**Prototype check** with 40 independent processes on one PostgreSQL 16 database: 30 of 40 accepted from an empty hour, 1 of 40 when 29 were used, 1 of 40 for the same incident, and 1 of 40 after a lease had expired.

### Tests

| Test                                             | Expected                                                        |
|--------------------------------------------------|-----------------------------------------------------------------|
| Two server processes, 50 starts at once, 29 used | Exactly 1 accepted                                              |
| Two server processes, 20 starts for one incident | Exactly 1 accepted; the count rises by 1                        |
| Refused by the hourly limit                      | No lease stays behind                                           |
| Success, error, time limit, closed browser       | Lease is free at once                                           |
| Server process killed during a run               | Lease is free after 60 seconds, not earlier; nothing half saved |
| Old run finishes after its lease was taken over  | Its result is refused; the new run is not disturbed             |
| Company A at its limit                           | Company B can start                                             |
| Two runs save when space for one is left         | Exactly 1 saved; the limit is not exceeded                      |

### Failures

| Failure                           | Behaviour                                                                                                 |
|-----------------------------------|-----------------------------------------------------------------------------------------------------------|
| A query or the run takes too long | The run stops. No partial cause is shown. Message: choose a shorter window                                |
| Database not reachable            | "Storage is not available, try again." Nothing is saved                                                   |
| Error in one part                 | The run fails as a whole, with an error number; details only in the server log, without telemetry content |
| Saving fails                      | No result is shown as saved, because investigation, snapshot and audit entry belong together              |
| Server restarts during a run      | The run is lost and can be started again after at most 60 seconds. Earlier runs are untouched             |
| Telemetry intake                  | Goes on during a run; it has its own queue                                                                |
| Comparing incidents fails         | The investigation stays valid; the page says that no comparison was possible                              |

A failed run is written to the audit log as "failed", without a diagnosis. The approval state of the incident does not change.

## 10. Benchmark

| \#  | Scenario                                | Expected                                        | Cause    | Impact              | Recovery |
|-----|-----------------------------------------|-------------------------------------------------|----------|---------------------|----------|
| 1   | Healthy system                          | No fault found                                  | no cause | none                |          |
| 2   | High latency in one service             | That service                                    | yes      | yes                 |          |
| 3   | Higher error rate                       | Where the errors start                          | yes      | yes                 |          |
| 4   | Failed dependency                       | The dependency                                  | yes      | yes                 |          |
| 5   | Database failure                        | The database, seen by inventory                 | yes      | yes                 |          |
| 6a  | CPU anomaly with slow requests (2 runs) | That service                                    | yes      | yes                 |          |
| 6b  | Memory anomaly, requests normal (1 run) | Observed anomaly, cause `Insufficient evidence` | no cause | none                |          |
| 7   | Cascading failure                       | The first service                               | yes      | direct and indirect |          |
| 8   | Several unrelated incidents             | Two problems, kept apart                        | both     | each on its own     |          |
| 9   | Too little data                         | `Insufficient evidence`                         | no cause | none                |          |
| 10  | Recovery after an incident              | Cause and recovery times                        | yes      | yes                 | yes      |

Ten scenarios, three live runs each: 30 runs. Evidence and false positives are checked in all of them.

### Checks are scored separately

One good number must not hide a bad one, so there is no combined score.

| Check            | Measured as                                                                                               | Target in the 30 runs      |
|------------------|-----------------------------------------------------------------------------------------------------------|----------------------------|
| Root cause       | Correct service **and** correct kind of failure in first place                                            | Every run that has a cause |
| Direct impact    | Correct, missing and wrong services                                                                       | No wrong, none missing     |
| Indirect impact  | Same, counted apart                                                                                       | No wrong, none missing     |
| Evidence         | Every ID exists, belongs to the company and window, and supports the value; every calculation is repeated | 100%                       |
| False positives  | A cause named in scenarios 1, 6b and 9; unrelated incidents linked; healthy services called affected      | 0                          |
| Observed signals | Every injected fault or anomaly is reported, also without a cause                                         | All                        |
| Recovery         | Recovery seen, and its time within two reading intervals of the real one                                  | 3 of 3                     |
| Repeatability    | The same stored data gives the same result twice                                                          | 100%                       |

### Order that keeps it honest

1.  Write the expected answers of the 10 scenarios.
2.  Seal the unseen variants, as described below. Commit their SHA-256 checksums **before** any scoring code exists.
3.  Develop and tune with the 10 known scenarios only.
4.  Freeze engine and settings in a commit.
5.  Do the 30 live runs. Then open the unseen variants **once**.

### Who writes the unseen variants

|                  | Preferred: a teammate                                                                      | If nobody is available: Claude                                                                                                |
|------------------|--------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| Author           | A teammate who does not work on the scoring. 20 variants are ideal; every single one helps | A generator script draws services, strength, noise and gaps with a secret random number. The drawn values are never displayed |
| What they get    | A short guide, the file format and a checking script. No scoring rules, no results         | The same format and checking script                                                                                           |
| Storage          | **Only with the teammate.** Never in the repository, the chat or this session              | Sent to you as one file and then removed from this session. You keep it closed                                                |
| Before scoring   | The teammate sends only the number of files and their SHA-256 checksums                    | The checksums are committed                                                                                                   |
| After the freeze | The files are handed over, compared with the checksums and run once                        | The same                                                                                                                      |
| Reported as      | "Independent"                                                                              | "Not independent": Claude also wrote the generator and knows its possible range                                               |

- Both groups can be combined. Their results are always reported **separately**.
- A file that does not match its checksum is not used, and the report says so.
- Until engine and settings are frozen, nobody opens the variants or tunes against them. The commit order proves that the checksums came first.

### Rules for counting

- Every started run counts. A run is repeated only if the test setup itself failed, with the reason in the report.
- The unseen result is reported as measured, misses included. If the rules are changed afterwards, these variants no longer count as unseen.
- All results are labelled synthetic. They say nothing about accuracy on real systems. The sealed benchmark stays closed.

## 11. Test shop

All fault injection stays inside `lab/`. AEGIS gets no switch, no command and no knowledge of the injected fault.

| Fault                   | How                                                                   | Safety limit                                          |
|-------------------------|-----------------------------------------------------------------------|-------------------------------------------------------|
| Database down           | The stock database container is paused                                | Resumed after at most 120 seconds                     |
| Database slow or full   | Waiting queries use up the connections                                | At most 5 connections, 120 seconds                    |
| High CPU                | One service calculates in a loop                                      | Half a core for the container, 120 seconds            |
| High memory             | One service reserves memory up to about 90%                           | Container limit of 256 MB, released after 120 seconds |
| Service down            | One container is stopped                                              | Started again by the same script                      |
| Slow or failing service | Any service, by share of requests                                     | 120 seconds                                           |
| Two separate faults     | A new direct path from gateway to inventory, next to the payment path | As above                                              |

- The switches work only when the shop starts with `LAB_FAULTS=1`, and are reachable only from the same computer.
- The script `lab/fault.py` knows a fixed list of faults. It accepts no free commands and no other containers.
- It records the real start and end of each fault in a file that AEGIS never receives. The benchmark compares against it.
- A normal start of the shop behaves as today; its 23 checks must still pass.

## 12. Recovery correction

**Fault:** AEGIS wants the response time to halve, even if it was never high. In the demo it was 40 ms before and 45 ms after, the errors went from 2 to 0, and the answer was "not recovered".

**New rule:** the cases that count as recovered today stay. One is added: the errors were there and are gone or at least halved, the earlier response time was not a problem (against the normal value, or below 1,000 ms if none is known), and it did not become clearly worse.

| Test                                | Expected                |
|-------------------------------------|-------------------------|
| Errors 2 to 0, 40 ms to 45 ms       | Recovered (new)         |
| Errors 2 to 0, 40 ms to 400 ms      | Not recovered           |
| Errors 2 to 0, 2,900 ms to 2,700 ms | Not recovered           |
| Errors 2 to 2, normal response time | Not recovered           |
| 2,900 ms to 90 ms, no errors        | Recovered (as today)    |
| No data afterwards                  | Inconclusive (as today) |

- One separate commit: `backend/app/core.py`, `lib/recovery.ts` and their tests, nothing else. It can be undone alone.
- The same table of cases runs against the Python and the TypeScript version, so they cannot differ.
- It is a different thing from the recovery signals on the new timeline, which come from stored telemetry: errors and time back to normal for at least 5 minutes and 10 requests.

## 13. Workbench

![Figure 11. Plan of the Workbench page. Pink is new; white exists today and gets better data.](assets/stage-2-2/figure-11.svg)

*Figure 11. Plan of the Workbench page. Pink is new; white exists today and gets better data.*

The existing page is extended, not rebuilt. It works by keyboard and on a phone, and never relies on colour alone.

## 14. Work order and risks

![Figure 12. Work order. The recovery correction, step 0, comes first. All earlier tests run again after every step.](assets/stage-2-2/figure-12.svg)

*Figure 12. Work order. The recovery correction, step 0, comes first. All earlier tests run again after every step.*

| Step | Work                                                         | Done when                                                                   |
|------|--------------------------------------------------------------|-----------------------------------------------------------------------------|
| 0    | Recovery correction, own commit                              | Its tests and all old tests pass                                            |
| 1    | Shop faults, expected answers, sealed variants               | 23 shop checks pass; checksums of teammate or fallback variants committed   |
| 2    | Migration 010, retrieval, telemetry scope, shared run limits | Separation, limits, simultaneous starts and rollback pass on both databases |
| 3    | Anomalies, dependencies, scoring                             | Known scenarios pass with fixed data. **Report to you**                     |
| 4    | Timeline, impact, snapshots, storage use                     | Evidence checks at 100%; behaviour with a full store tested                 |
| 5    | Related incidents                                            | No unrelated pair suggested                                                 |
| 6    | Workbench                                                    | Browser checks pass. **Report to you**                                      |
| 7    | Freeze, 30 live runs, unseen variants, documents             | Section 17 is complete                                                      |

All Stage 1 and Stage 2.1 tests run after every step, and you get a new backup file.

| Risk                                                          | Answer                                                            |
|---------------------------------------------------------------|-------------------------------------------------------------------|
| Unpushed work lives only in a temporary session               | Backup file after every step                                      |
| The fault already exists in the earlier window                | Checked; confidence at most medium, and the page says so          |
| Starting values of the scoring are my judgement, not measured | Tuned on known scenarios only, frozen, then tested on unseen ones |
| Snapshots use database space                                  | Fixed limits, visible use, policy required before production      |
| Services without traces                                       | Fewer points possible, low confidence, shown as missing           |
| Good synthetic results give false confidence                  | No accuracy claim for real systems                                |

## 15. Changes from version 2

|     | Version 2                                                          | Final version                                                                                                                                                       |
|-----|--------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| A   | Did not say whether shares use the 200 opened traces               | All shares, connections and impact counts are calculated in the database over all stored traces. Opened traces are examples only. Coverage is reported              |
| B   | One kind of data gave "insufficient evidence" for the whole result | Observed fault, observed anomaly, suspected cause and insufficient evidence are separate. A single abnormal signal is always reported. Three conditions for a cause |
| C   | Limits only                                                        | Use is shown, warnings at 80% and 95%, defined behaviour when full, no silent deletion, policy required before production                                           |
| D   | One run for the whole server; hourly limit without a method        | Shared leases and hourly count in the database, taken atomically; token, expiry, eight tests. Two small tables added to migration 010                               |
| E   | 20 variants written by Claude                                      | A teammate is preferred and keeps the files. The fallback is a generator whose drawn values stay hidden. Results reported separately                                |
|     | Scenario 6 always expected a cause                                 | Split into 6a (cause) and 6b (anomaly without a cause), because of B. Still 10 scenarios and 30 runs                                                                |
|     | Seven checks                                                       | Eight checks: "observed signals" added                                                                                                                              |
|     | Four new addresses                                                 | Five: own storage use added                                                                                                                                         |

Version 2 had added the ten requirements to version 1. Architecture, scoring formula, points, size limits, roadmap and work order are unchanged. One confidence rule was added: at most medium when fewer than 80% of the counted requests are stored.

## 16. Decisions

| \#  | Topic                | Your decision                                        |
|-----|----------------------|------------------------------------------------------|
| 1   | Snapshots            | Kept during Stage 2.2 within 256 KB, 20 MB and 40 MB |
| 2   | Unseen variants      | Independent author preferred; sealed fallback        |
| 3   | Related incidents    | Decided only by owner, admin, manager and SRE        |
| 4   | Place of this design | `docs/STAGE_2_2_DESIGN.md`                           |

No design decision is open. **One thing is needed from you by the end of step 1:** the name of a teammate who writes unseen variants, or a "no", so that the fallback is used. Work on step 0 and step 1 does not wait for it.

Not part of this approval: pushing to GitHub, deploying to staging, and the Vercel build guard, which accepts only the Stage 2.1 version.

## 17. Acceptance checklist

Stage 2.2 is marked complete only when every point is checked, with its proof in `docs/milestones/STAGE_2_2_IMPLEMENTATION.md`.

### Retrieval and separation

- [ ] All parts use the one retrieval layer; the import test passes
- [ ] Every query and address refuses another company's data, with tests
- [ ] Late, missing, shortened and expired data are shown as such
- [ ] Limits hold with a full company
- [ ] Changing the number of opened traces from 200 to 10 changes no score, share or impact; coverage is shown

### Cause, impact and evidence

- [ ] The score of every candidate can be recalculated by hand from the page
- [ ] A single abnormal signal is reported as observed; no cause is named unless all three conditions are met
- [ ] Confidence never appears as a percentage or probability
- [ ] No dependency from timing or log text alone
- [ ] Every statement leads to a snapshot item; changing a snapshot is refused by the database
- [ ] Storage use is shown; with a full store new runs are refused and every old snapshot is unchanged
- [ ] Test secrets do not appear in any snapshot, answer or log
- [ ] A telemetry run makes no Gemini request, also with a key present

### Related incidents

- [ ] Duplicate and similar follow the written rules and show reasons
- [ ] No double suggestion, also with two runs at the same time; rejected pairs stay away
- [ ] Nothing is merged without a person

### Benchmark

- [ ] Checksums of the unseen variants are older than the first scoring commit
- [ ] 30 live runs done; all eight checks reported apart, and every target reached
- [ ] Unseen variants opened once after the freeze and reported with misses; independent and generated ones apart

### Compatibility, reliability, rules

- [ ] Recovery correction is its own commit with its own tests
- [ ] Migration, rollback and second upgrade pass on PostgreSQL 16 and 18.7; the earlier version runs with the new tables
- [ ] All Stage 1 and 2.1 tests pass; the only allowed exception is the known `test_connections_are_reused`
- [ ] Incident lease and hourly limit hold with several server processes; all eight tests of section 9 pass
- [ ] Timeouts and failures behave as in section 9; memory stays under the limit
- [ ] Browser checks pass on a computer and a phone
- [ ] Fault injection exists only in `lab/`
- [ ] Roadmap, tracker, telemetry document and milestone document are updated; the six stages are unchanged
- [ ] `749cb87` is in the history; nothing was pushed or deployed without approval
