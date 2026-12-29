# Live checks, automatic detection and alerts

Three views of one platform: **live checks** (is it broken for visitors?), **automatic detection** (which service inside is broken?) and **code changes** (what was changed shortly before?).

## Live checks

AEGIS opens the public addresses of a company as a visitor would. When one stops answering it opens an incident, takes a first look with fixed rules (no AI model) and tells the team. No code, password or Git account is needed.

- Every address is opened once a minute. A status below 400 within 10 seconds is a good answer; redirects are not followed and the page itself is not read.
- Three failures in a row open one critical incident and send an [urgent message](#the-five-urgent-messages). Two good answers in a row end the trouble. If it fails again within an hour, the same incident is used and nobody is alarmed again.
- Before an incident is opened, AEGIS checks its own connection, so that a fault of AEGIS alarms nobody.
- One website belongs to one company, so that nobody sets up the same project twice. The name in the address counts; `http`, `www.` and the page after it do not. Members of that company get a button that opens it with its history. Others learn only that the website is used. Nobody has to prove that a website is theirs, so a stranger could take a name first; the operator must then free it. Companies that shared a website before this rule keep it.
- At most 5 addresses per company and 200 in all. Ports 80 and 443 only, IPv4 only.
- An address must be public. It is resolved for every check and the connection goes to exactly the address that was checked, so it cannot be used to reach a private network.

## Automatic detection

As soon as a company sends [telemetry](TELEMETRY.md), AEGIS looks at every environment once a minute. Nobody adds services one by one, and all services are judged by the same rules.

| Sign | When it counts |
|---|---|
| Requests fail | At least 5 in 5 minutes, at least 5% of all, and clearly more than before (20% while there is no earlier time to compare with) |
| Answers are slow | At least 20 requests, of which 5 and 10% are much slower than before |
| New errors in the log | At least 10 lines of a kind that was rare before |
| Crash, memory nearly full, not reachable, database trouble | By the rules of the [investigation](TELEMETRY_INVESTIGATIONS.md) |
| Sign-in fails | At least 10 requests in 5 minutes and 10% of all are refused (answer 401 or 403), and at least 5 times the usual share |
| A service or database does not answer | A failing service reports at least 5 times that it cannot connect. AEGIS knows from before who answered at that address |
| High CPU | Opens an incident, but sends no alert: a busy processor alone harms nobody |
| Silence | A service that sent data in every minute sends nothing for 3 minutes. Not judged for half an hour after AEGIS had to refuse data, or in the first 8 minutes after AEGIS itself started |

- A sign must be there in two looks in a row. After a first sign AEGIS looks again after 20 seconds, not after a minute. "Before" is the half hour before the last 15 minutes. Trouble that was always there does not count.
- One environment has one open incident. Services that join are added to it. A separate second cause is told again.
- The alerting tool of a company can report too ([how](RELEASE_STORY.md#how-each-part-works)). The alert and the detection then share one incident.
- AEGIS investigates at once with fixed rules, without an AI model, and names a **suspected** cause or says that it is not clear. For synthetic data the [AI agent](AI_AGENT.md) then writes a second message to Slack. A person must confirm it, and nothing is repaired automatically.
- When the last five minutes look normal in two looks, the incident ends and the whole course is investigated once more, unless a person has already decided about the cause. If the same trouble comes back within 30 minutes, the same incident goes on.
- After 5 hours of trouble, or an hour without any data, AEGIS stops comparing.
- Data marked "historical" is never watched. An owner or admin can switch the detection off per environment.
- The rules of the investigation and its scoring were not changed. So the message can name a stopped service or database while the investigation page still names the service in front of it. The limits above are in [`detection.py`](../backend/app/detection.py).

### The live map

The page **Service map** starts with "Your platform now": every part of the platform, who calls whom, and how each part is doing. It works for any kind of platform, because it is drawn from the data that arrives and no name is special.

- **Parts:** the website (from the live check), services, databases, queues, and external services such as a payment provider. The last three send no data themselves, so AEGIS shows what their callers see.
- **Arrows** come only from traces. An app that sends only logs or metrics gets boxes without arrows.
- **Trouble** means: at least 5 requests and 5% failed in the last 5 minutes, or 20 requests with a 95% time that is much slower than in the 25 minutes before. Silence, a crash and full memory come from the automatic detection.
- **"Look here"** marks a part in trouble that calls no other part in trouble. It is a hint, not a proven cause.
- A service that stopped keeps its place for 30 minutes. A part that nobody has used yet is not on the map.
- **Not seen:** a connection that a library gives up without writing a step. Then the service in front of the database is marked, not the database. Answers 400 to 499 do not count as failures here; many refused sign-ins are noticed by the automatic detection.
- The page loads the map again every 20 seconds while it is open. The code is in [`live_map.py`](../backend/app/live_map.py).

### Measured

Synthetic data only, replayed minute by minute with [`lab/benchmark/detect.py`](../lab/benchmark/detect.py) on 28 December 2026. This says nothing certain about real systems.

| Test | Result |
|---|---|
| The ten known scenarios (S06 counts twice), which existed while the rules were written | 9 of 9 faults with enough data noticed after 127 s; the healthy one and the one with too little data stayed quiet |
| 12 new faults in a shop with other services, first try | 11 noticed after 127 to 247 s. **Missed:** cart errors in 3% of the requests, below the limit |
| The cause in those 11 | Right service named in 9. Memory and CPU without an effect on requests: service shown, cause left open |
| The real services of the [test shop](../lab/README.md), run without Docker, two faults one after the other | Failing payments: alert after 91 s. Slow stock service: alert after 178 s. Both times the right service, and one incident each. "Working again" came 6.5 minutes after the first fault had ended |
| 6 healthy shops, 65 minutes each, some with many refused requests, warnings and slow requests | No incident |

**Three different platforms** (fraud checker, food orders, train tickets) with real programs and 11 faults: 9 noticed, 6 causes right, no false alarm in 4 copies without a fault. [Full table](results/platform-test.md), also with the later improvements.

Results of the new scenarios: [`detection-new.json`](../lab/benchmark/results/detection-new.json).

## Code changes from GitHub

An owner or admin chooses **Connect a repository** on the Monitoring page and pastes two values into GitHub (**Settings → Webhooks → Add webhook**). No GitHub login and no access to the code is needed.

- AEGIS stores every push to the main branch: time, who pushed, first line of the message (secrets hidden), and at most 200 file names. Never the content.
- An incident shows the changes of the 24 hours before it began. One whose folder, file or repository has the name of a suspected service comes first, and is also in the alert.
- A change shortly before a fault is a hint, not a proof. The investigation does not use it.
- A message counts only with a valid signature. The secret is shown once and is stored readable, because GitHub's method needs it; it only allows reporting changes.
- At most 10 repositories and the newest 1,000 changes per company. A push whose message is larger than 256 KB is refused; GitHub shows it as failed. GitHub does not send it again by itself, also not when the server was asleep.
- The time is that of the push. When it reached the running system is not known.

## Alerts

### The five urgent messages

Five faults stop a platform for its users, so their message begins with **URGENT** and goes out at once by email and to the company's Slack channel.

| Fault | First line of the message |
|---|---|
| Website down | The website does not open: Shop |
| Backend stopped | payment does not answer / has stopped / crashed |
| Server errors | Server errors in payment |
| Database down | The database PostgreSQL cannot be reached |
| Sign-in fails | Many users cannot sign in |

- Each message says **what happened**, **why, probably**, and what to **check first**. Then it asks: "Do you want to fix it yourself, or should AEGIS suggest a repair?"
- Two links answer the question. **I will fix it** opens the incident, where the person chooses "I'm on it" and the others hear of it. **Show what AEGIS suggests** opens the analysis.
- The reason comes from the errors that the platform itself reported, by fixed rules without an AI model ([`urgent.py`](../backend/app/urgent.py)). It is a hint, not a proof. Without an error text the message says "Not known yet".
- Nothing is repaired without a person. An answer typed in Slack does not reach AEGIS, because the app may only write.

### Who gets them

- Sent for critical and high incidents, whether a live check, the automatic detection, a person or Alertmanager reported them.
- **Email:** every member of the company, at most 20 people per incident. The company can switch emails off; each person can stop their own. At most `AEGIS_ALERT_MAIL_PER_DAY` (150) for all companies, counted since the server started.
- **Slack:** one channel per company, in the company's own Slack. An owner or admin chooses **Connect Slack** and allows AEGIS; AEGIS makes the channel `aegis-alerts` (or `aegis-alerts-[company]` if the name is taken), adds that person and shows everyone in the company a link to join. The link lets in only people who are in that Slack already. For new people an owner or admin can paste Slack's own invite link once; members of the company then see **Join our Slack**, and it is in the invitation email. AEGIS cannot make that link, and Slack ends it after some time. A company's incidents go only to its own channel.
- Without the button (see below) a webhook address can be pasted instead. It is a secret, and is stored in the database without encryption of its own.
- **I'm on it** in the Workbench shows who works on an incident, and tells Slack once.
- An alert that fails is not sent again. The reason is in the server log.

## Setting up the Connect Slack button

Once per AEGIS server. AEGIS asks for two rights: make public channels, and write messages. It cannot read messages.

1. Open <https://api.slack.com/apps>, **Create New App**, **From a manifest**, choose a workspace, and paste this as JSON (with the address of your own website):

```json
{
  "display_information": { "name": "AEGIS" },
  "features": { "bot_user": { "display_name": "AEGIS", "always_online": true } },
  "oauth_config": {
    "redirect_urls": ["https://aegis-incident-investigation.vercel.app/slack/connected"],
    "scopes": { "bot": ["channels:manage", "chat:write"] }
  },
  "settings": { "org_deploy_enabled": false, "socket_mode_enabled": false, "token_rotation_enabled": false }
}
```

2. Under **Manage Distribution**, activate public distribution. Otherwise only the workspace of step 1 can connect.
3. Under **Basic Information**, copy the Client ID and Client Secret into `AEGIS_SLACK_CLIENT_ID` and `AEGIS_SLACK_CLIENT_SECRET` on the server. `AEGIS_WEB_URL` must be set too.

- Slack's access key is stored encrypted, with a key made from the Client Secret. A new Client Secret means that every company must connect again.
- **Disconnect Slack** makes AEGIS forget the key. To take the rights away completely, remove the app AEGIS in Slack as well.
- If the app is removed or the channel is deleted in Slack, the page shows "Not connected" after the next alert. Emails go on.

## Limits

- **While the server sleeps nothing is checked.** A free Render server sleeps when nobody uses it. For real monitoring it must always be on. The page shows the time of the last check.
- One server and one place: a fault that only some visitors see is not noticed, and a check that needs a login is not possible.
- A page that answers but is wrong inside counts as working. A health address that tests the database and other parts sees more.
- A live check shows *that* something is broken. The cause needs [telemetry](TELEMETRY.md).
- Two running servers would both check. The database lets only one of them open the incident.
