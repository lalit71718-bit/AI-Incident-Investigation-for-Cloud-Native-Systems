# Stage 3: Remediation and Recovery

How AEGIS gets from an investigated incident to a repaired service, and how it proves the repair. Results and open points: [milestone record](milestones/STAGE_3_IMPLEMENTATION.md). Run it yourself: [lab/README.md](../lab/README.md#remediation-demo).

```mermaid
flowchart LR
  A[Investigation<br/>saved evidence] --> B[Recommendation<br/>fixed rules]
  B --> C[Request]
  C --> D{Person<br/>decides}
  D -- reject --> X[End]
  D -- approve --> E[Dry run<br/>simulation]
  E --> F{Conditions<br/>checked again}
  F -- not met --> X
  F -- met --> G[Restart, or release taken back,<br/>in the isolated test shop]
  G --> H[5 minutes of<br/>new telemetry]
  H --> I[Recovery check]
  I --> J[Final report]
```

No AI model takes part. The same saved evidence always gives the same recommendation.

## What AEGIS can and cannot do

| Action | Risk | Executed? | Recommended for |
|---|---|---|---|
| `restart-service` Restart one service | medium | **Yes, only in the isolated test shop** | errors, slow, CPU, memory, not reachable |
| `rollback-release` Take the new version back | medium | **Yes, only in the isolated test shop**, and only when the pipeline named the commit ([how](RELEASE_STORY.md)) | everything, when a new version went live shortly before; otherwise errors, dry run only |
| `scale-service` Give the service more capacity | medium | No, dry run only | slow, CPU, memory |
| `restore-database` Bring the database back | high | No, dry run only | every database problem |

The list is in the program (`backend/app/remediation/registry.py`). Nobody can add an action through the API, a setting or telemetry. A dry-run-only action can be requested, approved and simulated, but every way to execute it is refused.

**Never executed**, also when the action is allowed: a target from a cause with low confidence, or a target whose name is not a plain service name.

## Strength of a recommendation

It is never stronger than the confidence in the cause, and never stronger than the reason for this kind of action:

| Failure | Restart | Other action |
|---|---|---|
| Memory full, not reachable | up to strong | more capacity: weak |
| A new version went live shortly before | weak | take it back: up to strong |
| Errors, CPU | up to moderate | previous version or more capacity: weak |
| Slow | weak | more capacity: weak |
| Database | – | bring it back: up to moderate |

Without a named cause there is no recommendation. The page then says why and what is missing.

## Steps and rules

| Step | Who | Rules of the server |
|---|---|---|
| Request | everybody who may investigate | A person has confirmed the cause; the recommendation comes from the newest investigation and is named by its checksum; not requested already |
| Approve or reject | Owner, Admin, Manager, SRE | Reason needed; only once; refused if somebody changed the request meanwhile. An approval ends after 60 minutes |
| Cancel | the same people, and who requested it | Before the execution, with a reason |
| Dry run | everybody who may investigate | Reads only. Shows the five conditions, the expected result, risks and the check afterwards |
| Execute | Owner, Admin, Manager, SRE | Everything below, checked again at this moment |
| Check recovery | everybody who may investigate | After the 5 minutes; up to 10 times, all results are kept |

Auditors read everything and change nothing. One person may request **and** approve; the page and the report say so.

States: Pending approval → Approved → Execution in progress → Completed or Failed; or Rejected or Cancelled. The database allows only these ways.

**Before an execution** all of this must be true:

1. The request is approved, the approval has not ended, and the person who approved it may still approve.
2. A dry run passed after the approval, at most 15 minutes ago.
3. There is no newer investigation, and the confirmation of the cause still stands.
4. The action and the target are on the list, and the shop is connected and knows the target.
5. The telemetry of the last minutes still shows the trouble.
6. Nothing else runs in this environment, and the last execution has been watched to its end.
7. The person typed the name of the target.

AEGIS then writes the start to the database, asks the agent, and writes the end. A request can be executed once. No answer within the time limit (60 seconds, 110 for taking a release back) is "No answer in time", a stopped server is "Result not known"; both count as failed, never as success.

If the server stops in the middle of an execution, nobody has to open a page. AEGIS looks for such executions when it starts, every 15 seconds while a test shop is connected, and before every step of a remediation. 30 seconds after the deadline the result is "not known". The deadline counts as the end, so the 5 minutes of the recovery check and the block for the next change begin there and not at the moment when somebody noticed. A server without a test shop looks at its start and then every 6 hours, so that it does not keep a sleeping database awake. No execution is ever repeated.

## The way into the test shop

AEGIS itself runs no command. It sends `restart`, a service name and a run number to a small agent (`lab/control.py`) next to the shop.

- **Off by default.** It works only if four settings are present: address, key, one company and one environment. Address: this computer only. Always off with `AEGIS_PUBLIC=1`, so never on Render.
- Only for data marked "synthetic".
- The agent has its own list: one operation, four services, one Docker project. It listens on 127.0.0.1 and wants a key of at least 32 characters. The same run number never restarts twice.

| Setting of the backend | Meaning |
|---|---|
| `AEGIS_DEMO_CONTROL_URL` | `http://127.0.0.1:8098` |
| `AEGIS_DEMO_CONTROL_TOKEN` | key, the same as for the agent |
| `AEGIS_DEMO_CONTROL_ORG` | id of the one company |
| `AEGIS_DEMO_CONTROL_ENVIRONMENT` | the one environment, for example `lab` |

## Recovery check

An answer of the shop or a successful restart is never a recovery. AEGIS compares three periods of stored telemetry, with the reader and the limits of the investigations (Stage 2.2):

| Period | Length |
|---|---|
| Normal times | the period before the incident, from the saved evidence |
| Before the action | up to 5 minutes |
| After the action | 5 minutes, beginning 15 seconds after the end of the restart |

It looks at the target and at the services it affected: failed requests, response time, reachability, database calls, error lines, CPU, memory. It reads 20 seconds after the period, because telemetry arrives late.

| Result | When |
|---|---|
| **Recovered** | Every signal that was abnormal before is normal over the whole 5 minutes, nothing new is abnormal, and there is enough telemetry |
| **Partially recovered** | Something that users feel is better or gone, but something is still abnormal or new trouble began |
| **Not recovered** | What users feel is still abnormal, and nothing of it improved. Also when a larger share of the requests of the target or of an affected service fails than before. The report gives the figures before and after and draws no conclusion from their difference, because one request at the edge of a window can turn it around |
| **Insufficient evidence** | Fewer than 10 requests, telemetry that stops more than 60 seconds before the end, or no trouble in the minutes before the action |

- "Better": the share of failed requests, or the extra response time, fell to half or less.
- As long as the requests of a service fail as before, or fail now and did not before, nothing else at this service counts as better: failing answers can be fast. A service that fell silent does not count as better either.
- Fewer than 10 requests of which some failed: insufficient evidence. The reason names the numbers.
- Log lines that stop: good news only if normal times had hardly any (fewer than 3 expected in 5 minutes) and the requests were measured. Otherwise they may be missing.
- The result, the numbers, the thresholds and up to 20 original records of each period are saved with a checksum.

Each result has its own words in the check and in the report. Only "Recovered" says that the trouble ended **after** the action, and it does not prove that it ended **because of** it.

Checks of version `3.0-verify-1` keep what was stored, also a wrong "Partially recovered". Check the recovery again to judge the same 5 minutes with the present rules. Their reports use the present words.

## Records and report

- **Audit log** (append-only, as before): `remediation_requested`, `_approved`, `_rejected`, `_cancelled`, `_dry_run`, `_started`, `_finished`, `_verified`, and `_refused` for refused attempts.
- **Refused attempts:** every request, decision, dry run, execution and recovery check that AEGIS refuses is in the log, whatever the reason: a missing right (also of an auditor), a wrong confirmation, an invalid entry, a wrong state, too many attempts, or a check that comes too early. Each entry has the person, the company, the time, the step, the reason, its code and the role. An attempt at an incident that the company does not have is stored without the incident, only in the log of the person's own company, and names nothing of the other company. The page of an incident cannot show these entries. An entry with characters that cannot be stored, a nested body or no valid JSON is refused with code 400; the log says why and repeats nothing of it. Not in the log, on purpose: requests without a login, requests for a company that the person is not in, and bodies over the size limit. They are refused before a step or a company is known.
- **Execution history** of the company: who, what, when, dry run or real, result, approval, recovery.
- **Final report** as Markdown or JSON, only from stored records. It keeps apart: measured facts, conclusions of the rules, recommendations, decisions of people, execution, and the result of the recovery check.

## API

All under `/api/incidents/{incident}/remediation`. Another company's incident or request is "not found".

| Address | Use | Right |
|---|---|---|
| `GET` (base) | recommendations and requests | read |
| `POST` (base) | request an action: `recommendationSha256` | investigate |
| `POST /{request}/decision` | `decision` (approve, reject, cancel), `reason`, `revision` | `remediation:approve`; cancel one's own: investigate |
| `POST /{request}/dry-run` | simulation | investigate |
| `POST /{request}/execute` | `revision`, `confirm` (name of the target) | `remediation:execute` |
| `POST /{request}/recovery` | recovery check; 425 while it is too early | investigate |
| `GET /{request}/report?format=md` | final report, also `json` | read |
| `GET /api/orgs/remediation-history` | history of the company | read |

## Database: migration 012

Three new tables, nothing else changes: `remediation_requests`, `remediation_runs` (dry runs and executions), `remediation_verifications`. Rules the database enforces by itself, whatever the program does:

- a company's request belongs to an incident and an investigation of the same company;
- no execution without a valid approval; one execution per request; one at a time per environment;
- a recovery check only after a finished execution;
- a proposal, a decision and a finished run cannot be changed; nothing can be deleted or emptied.

Removal by hand: `migrations/rollback/012_remove.sql`, after a backup. It deletes the remediation records and must run before the removal of 011 and 010.
