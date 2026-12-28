# The AI agent

The first part of Stage 2.3. When AEGIS has opened and investigated an incident, an AI model (Google Gemini) reads the same saved evidence and writes a short report for a person:

- what happened and who is affected
- the likely cause, with the evidence behind it
- what to do next, in order; everything that changes the system is marked "needs approval"
- which data is missing

It is a **second opinion**. The [fixed rules](TELEMETRY_INVESTIGATIONS.md) decide alone what the investigation says, and the agent is not told which service they suspect. The page shows whether both agree.

## How it works

1. The agent gets an overview: the services, the time windows, the number of requests and the abnormal signs that were measured.
2. It asks for more with read-only tools: service calls, details of one service, error lines, paths of bad requests, code changes. At most 6 rounds and 14 tool calls.
3. It reports. If it names no cause although there are abnormal signs, it is asked once more, without a hint which service it could be.
4. Plain code checks the report. A service that does not exist is removed. An evidence id counts only when a tool really returned it. Without evidence about the named service the confidence becomes "low" and the page says that it is a guess; a code change alone is no evidence of trouble.
5. Code also looks for the times, percentages and counts of the text in what the tools returned. Numbers that are not there are listed under "Check these numbers". Shares may be worked out from two counts; other calculations and words like "about" are not checked.

When the pipeline of a company reports its new versions ([RELEASE_STORY.md](RELEASE_STORY.md)), the agent also sees the changed lines (at most 1,200 characters each) and compares them with the error lines. From GitHub it gets only the names of the files.

It starts by itself after the automatic detection has opened an incident, and the result goes to Slack as a second message. The alarm never waits for it. For other incidents a person presses **Ask the AI agent** in the Workbench.

## What it cannot do

- **It changes nothing.** It has no tool for that. Its steps start nothing; decisions stay in the approval gate, which works with the rules only.
- **It does not detect.** The [detection](MONITORING.md) is done by rules once a minute. A model would need more than a thousand requests a day for each environment.
- **No real data.** Only environments marked "synthetic" are sent, because Google may use what it gets on the free tier to improve its products. For all others the page says why there is no report. Names of people and of the company are not sent.
- **The text can be wrong.** Code checks that evidence exists, not that a sentence is true. The evidence lines on the page are written by code from the stored numbers; the other sentences are written by the model.
- Instructions hidden in telemetry could mislead it. It then writes a wrong report, but can do nothing else.

## Limits

| | |
|---|---|
| One company | 20 reports a day |
| Whole server | `AEGIS_GEMINI_DAILY_CAP` requests a day, shared with pasted text. One report needs about 3 to 7 |
| At the same time | One report; up to 4 wait |
| Time | Usually under a minute. It gives up after about 3 minutes, and waits 25 seconds once when Google's limit per minute is reached |

When the model fails, the page says so and the result of the rules stays. Google can answer with another model than the one that was asked for, so the page shows the one that really answered.

## Measured

Real requests to `gemini-3.5-flash-lite` on 28 December 2026 with generated faults ([`detect.py --agent`](../lab/benchmark/detect.py), all answers: [`agent-2026-12-28.json`](../lab/benchmark/results/agent-2026-12-28.json)). Each fault once. Right means: exactly the services with a fault, none missing and none added.

| Faults | AI agent right | Rules right |
|---|---|---|
| 6 that nobody had looked at before (third shop, U3 to U8) | 5 of 6 | 5 of 6 |
| 13 from the second and third shop, used while the agent was changed | 13 of 13 | 11 of 13 |
| 9 known benchmark scenarios, used while the agent was changed | 8 of 9 | 8 of 9 |

- **What it missed:** when there were two faults at once it named only one of them, twice (U6, S08). The rules found both.
- **What the rules missed:** full memory or a busy processor that did not disturb requests. They leave the cause open there; the agent names the service.
- It never named a healthy service, and no evidence had to be removed.
- An earlier version was clearly worse: it often said that nothing was wrong when a service was only slow or full. It now gets the measured signs and is asked once more. That is why only the first row counts as a test.
- With the real test shop it named the right service, but wrote as a fact that a harmless code change was the reason. It is now told that a change is only a hint, and the page and Slack always add this sentence. The wording was changed after the table was measured; the table has no code changes in it.
- 28 small, generated faults with clear signs say nothing certain about real systems. The older Gemini path for pasted text was right for only 3 of 10 faults of a larger demo system.

### Measured again after the changes for releases and numbers

The same 28 faults, once each, on the same day ([answers](../lab/benchmark/results/agent-changed-2026-12-28.json)). This is a check that nothing became worse, not a new test: the faults were known.

- 26 of 28 right, as before. The two misses are the same: only one of two faults was named (U6, S08). No number was marked as unknown.
- Three faults got an invented release with the line that causes the error. The agent named the right service and that line in 3 of 3.
- The same three faults got a harmless release instead (a changed colour in the README). It named the right service in 3 of 3 and did not call the change the cause, but **in 2 of 3 it still advised to roll back**. So a rollback in its steps does not mean that the release is guilty. One of these six cases was asked a second time, because Google's limit was reached.
