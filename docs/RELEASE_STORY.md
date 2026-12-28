# One incident, from the bad release back to a healthy shop

The story for the demo: an online shop, one real failure, one investigation, one decision, one checked recovery. It closes the software cycle (SDLC): the corrected code goes back through Git and the pipeline to the running shop.

**AEGIS is a plugin for the pipeline that a company already has.** It does not replace Git, the pipeline or the monitoring. It listens to them, explains what broke, and after a person's yes it sends the correction through the same pipeline.

```mermaid
flowchart LR
  D[Developer] -->|commit| G[(Git)]
  G --> P[Pipeline<br/>test, build, deploy]
  P -->|new version| S[Online shop]
  P -->|"message: version, commit, changed lines"| A[AEGIS]
  S -->|logs, metrics, traces| A
  S --> R[Alert rule<br/>more than 5% of orders fail]
  R -->|webhook| A
  A --> I[Cause by fixed rules<br/>+ report of the AI agent]
  I --> H{A person<br/>decides}
  H -->|yes| T[Take the commit back<br/>with a new commit]
  T --> G
  A -->|5 minutes of new telemetry| C[Recovery checked]
```

## The story

| Step | What happens |
|---|---|
| 1. The change | A developer pushes version 1.1.0 of the payment service: *Print the bank name on the receipt* |
| 2. The pipeline | The tests pass, the version is built and goes live. The tests cover cards and cash. Nobody tested UPI |
| 3. The failure | The new line reads the bank from `card:hdfc`. UPI has no bank, so the program crashes: `IndexError: list index out of range`. 8 of 20 customers pay with UPI |
| 4. The alert | More than 5% of the orders of a minute fail, for 30 seconds. The alert opens an incident. It says only what customers feel, and names no cause. The [automatic detection](MONITORING.md) sees the same trouble and goes on with this incident, so there is only one |
| 5. The question | AEGIS investigates by itself. The question is: *which service started this failure, and what changed there?* |
| 6. The answer | Fixed rules name `payment-service`. AEGIS shows the release that went live just before the first failure, with the changed lines |
| 7. The AI agent | Gemini reads the same evidence, with the changed lines, without knowing the answer of the rules. It writes what happened and what to do. Code checks what it cites ([AI_AGENT.md](AI_AGENT.md)) |
| 8. The decision | A person confirms the cause. Another person reads the change and approves *Take the new version back* |
| 9. The correction | AEGIS asks the agent of the shop to undo exactly this commit with a new commit. The tests run, `main` gets it, the pipeline builds and deploys it |
| 10. The proof | After 5 minutes of new orders AEGIS compares before and after. Only the telemetry can say "recovered" |

## Run it

After `demo.sh start` ([demo script](DEMO_SCRIPT.md#set-up-the-demo-computer)):

| When | Command | |
|---|---|---|
| Once | `bash harness/demo/demo.sh shop` | The shop with its own Git repository in `lab/.shop` |
| 25 minutes before | `bash harness/demo/demo.sh orders` | Normal orders, and the alert rule in the same window |
| The story | `bash harness/demo/demo.sh release` | Shows every stage of the pipeline. The incident appears in AEGIS after about 40 seconds |
| At any time | `bash harness/demo/demo.sh history` | The commits: the release, and the one that takes it back |
| At the end | `bash harness/demo/demo.sh compare` | The truth beside AEGIS, Gemini and two simple guesses |
| Without AEGIS | `bash harness/demo/demo.sh undo` | Takes the version back by hand |

For the next run, wait 25 minutes with normal orders, then `release` again.

## How each part works

**The message of the pipeline.** One log record to the normal intake of AEGIS, with the key of the telemetry connection. The names come from the OpenTelemetry conventions where these have one. Every pipeline can send it with one HTTP request, for example as the last step in GitHub Actions or Cloud Build. Sender: `tell()` in [`lab/pipeline.py`](../lab/pipeline.py).

| Attribute | Example |
|---|---|
| `event.name` | `deployment` |
| `service.version`, `service.version.previous` | `1.1.0`, `1.0.0` |
| `vcs.ref.head.revision`, `vcs.ref.base.revision` | the new and the old commit, 40 characters |
| `vcs.change.title`, `vcs.change.files`, `vcs.change.diff` | optional: the text of the commit, the files, the changed lines (at most 3,000 characters) |
| `deployment.reason` | `takes back 1a2b3c4` when it only undoes something |

AEGIS hides known patterns of secrets in it, like in every record. It never receives the name of the developer: the page shows what changed, not who is to blame.

**The alert.** `POST /api/webhooks/alertmanager` accepts the format of the Prometheus Alertmanager. With the key of a telemetry connection as bearer token, the incident is opened in the company of that key, with the stored telemetry of its environment. The rule of the shop: [`lab/alert.py`](../lab/alert.py). A key that can send telemetry can now also open incidents; it can read nothing. The incident is critical, so the team of this company also gets a message by email and in Slack, if these are set up ([MONITORING.md](MONITORING.md)).

**One trouble, one incident.** The automatic detection usually notices the same failure a minute later. It then goes on with the incident of an alert that came at most 15 minutes before from the same environment: it investigates, sends the suspected cause and the new version to Slack, starts the AI agent and ends the incident when the signs are gone. When the detection was faster, the alert becomes an entry in its incident. After a person has decided about a cause, the detection starts no new investigation of its own, because that would make the approval invalid.

**The rules.** The points for a cause are the same as before and do not use releases. A release only decides which *action* is recommended:

| The last release of the suspected service | Recommendation |
|---|---|
| went live at most 30 minutes before its first failure | **Take the new version back** first, up to "strong". A restart becomes "weak" |
| older, only after the failure began, of another service, or itself only undoes something | as before: restart first. Taking back is a dry run only |
| fits, but another version went live meanwhile | Taking back is recommended, but a person has to look first |
| fits, but the message names no commit | the same: AEGIS does not know what to take back |

That both happened together is a hint, not a proof. The page says so.

**Taking it back.** Everything from [Stage 3](STAGE_3_REMEDIATION.md) stays: request, approval by a person with the right role, dry run, typed name, one execution at a time, audit log. In addition the commit that is live must be the commit of the recommendation. The agent accepts only one service, one kind of order and a commit of 40 characters, and it refuses when `main` has newer commits. Nothing is deleted from the history.

**What AEGIS executes:** two things, and only in the isolated test shop. Taking one release back, and restarting one service. A public server executes nothing.

## Limits

- The shop, its orders and the failure are made for this demo. The Git repository, the tests, the build, the deployment and the crash are real.
- Git and the pipeline are on the same computer. With a repository on GitHub, the agent would push the same branch and open a pull request. This is not built.
- Taking a version back is the first aid, not the repair of the program. The developer still has to handle UPI and add a test for it.
- A release that changes a database cannot always be taken back like this. AEGIS warns about it, but does not check it.
- One service has a pipeline here. A release that breaks *another* service than the one that was released is shown on the page, but not recommended.
