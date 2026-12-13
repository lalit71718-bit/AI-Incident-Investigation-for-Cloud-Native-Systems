# Practitioner feedback

**Status: no practitioner feedback has been collected yet.** Nothing below is a result. This file holds the plan and the questions; real answers are added only after a real person gave them, with their permission.

## Who counts

Someone who has handled production incidents (SRE, DevOps, platform or backend engineer on call). Any seniority; say how many years and what kind of systems. A company name is not needed. Do not share any client or employer data in either direction.

## What to show them (10 minutes)

1. The 3-minute demo video, or a live screen share of the workbench: submit an alert, watch the steps, open the cited evidence, correct or approve a diagnosis (dry run only).
2. The honest limits: prototype, synthetic or demo-app telemetry only, no automatic changes.

## Questions (copy as-is, record the answers verbatim)

1. How do you start an investigation today, and how long does the first useful hypothesis take?
2. Would a ranked list with cited log lines, metrics and traces change that? What would you want cited that is missing?
3. Which part would you not trust, and why? (Probe: confidence labels, the "citations verified" badge, the dry-run action.)
4. Is the approval step (confirm / correct / reject, then approve or block) in the right place? What would make you skip it?
5. What would stop your team from trying it (data leaving the company, cost, setup effort, alert noise)?
6. What would you need to see in an evaluation to believe the accuracy numbers?

## Responses

| Date | Role and experience (anonymised) | Permission to quote? | Key points |
|---|---|---|---|
| (none yet) | | | |

## If no practitioner can be reached before the finale

State the assumptions openly instead (they are now listed in the README) and say so in the demo: for example "we assume on-call engineers receive alerts as short text lines and can read cited evidence faster than raw logs; this has not been tested with practitioners".
