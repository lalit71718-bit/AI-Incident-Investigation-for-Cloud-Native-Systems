# AEGIS documents

Start with the [main README](../README.md). **Current** documents describe the accepted version. **History** documents describe an earlier day and are kept as they were; where they differ, the current ones are right.

## Current

| Document | Content |
|---|---|
| [ROADMAP.md](ROADMAP.md) | The six stages and their status |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Diagrams: the way of an incident, the parts, the data, the evaluation |
| [TELEMETRY.md](TELEMETRY.md) | How logs, metrics and traces arrive; limits; way back for migrations 008 and 009 |
| [TELEMETRY_INVESTIGATIONS.md](TELEMETRY_INVESTIGATIONS.md) | Rule-based investigation: answers, impact, timeline, evidence, related incidents |
| [AI_AGENT.md](AI_AGENT.md) | The AI agent: how it works, what it cannot do, results |
| [MONITORING.md](MONITORING.md) | Live checks, automatic detection, code changes, alerts |
| [FAILURE_REHEARSAL.md](FAILURE_REHEARSAL.md) | Would AEGIS find the cause? Pretend failures on a copy of the normal data, and how the predictions were checked |
| [STAGE_3_REMEDIATION.md](STAGE_3_REMEDIATION.md) | Recommendation, approval, dry run, execution, recovery check, report |
| [RELEASE_STORY.md](RELEASE_STORY.md) | The story for the demo: a bad release, an alert, the cause, the way back through Git and the pipeline |
| [API.md](API.md) | All addresses of the backend and who may use them |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Where AEGIS runs and how the services are set up |
| [STAGING_RELEASE_CHECKLIST.md](STAGING_RELEASE_CHECKLIST.md) | Everything before, during and after the next staging release; branches and merge order |
| [backend/README.md](../backend/README.md), [lab/README.md](../lab/README.md), [harness/README.md](../harness/README.md), [harness/browser](../harness/browser/README.md), [lab/benchmark](../lab/benchmark/README.md) | Each part of the repository |
| [REPOSITORY_AUDIT.md](REPOSITORY_AUDIT.md) | What was wrong in the documents on 28 December 2026, what was corrected, what is open, and the state of the branches |
| [Three demo websites](../lab/demo-sites/README.md) | A shop, a hospital and a wallet that you break with a button in front of the judges. They work with the live AEGIS |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md), [JUDGE_GUIDE.md](JUDGE_GUIDE.md) | What to show and say. The judge guide is for the live site, which has no test shop |
| [PRACTITIONER_FEEDBACK.md](PRACTITIONER_FEEDBACK.md), [LEAST_PRIVILEGE.md](LEAST_PRIVILEGE.md), [INTEGRATION_EFFORT.md](INTEGRATION_EFFORT.md) | Questions, a read-only role and an effort estimate. Plans, nothing measured |
| [CONTRIBUTION.md](CONTRIBUTION.md), [PROVENANCE_AND_LIMITATIONS.md](PROVENANCE_AND_LIMITATIONS.md) | What is ours, and where data comes from |

## Milestone records

| Stage | Record |
|---|---|
| 2.1 | [STAGE_2_1_FINAL_VERIFICATION.md](milestones/STAGE_2_1_FINAL_VERIFICATION.md) |
| 2.2 | [STAGE_2_2_IMPLEMENTATION.md](milestones/STAGE_2_2_IMPLEMENTATION.md) |
| 3 | [STAGE_3_IMPLEMENTATION.md](milestones/STAGE_3_IMPLEMENTATION.md) |

Stage 1 has no record of its own; its checks are in the [execution tracker](40_HOUR_EXECUTION_TRACKER.md).

## History

| Document | Date and content |
|---|---|
| [REQUIREMENTS_PROGRESS.md](REQUIREMENTS_PROGRESS.md) | 13 December: 52 requirements of the organizers. Not counted again since |
| [EVALUATION.md](EVALUATION.md), [SCENARIOS.md](SCENARIOS.md), [results/](results/README.md) | December: accuracy of the Gemini path with injected faults |
| [PHASE1_REPORT.md](PHASE1_REPORT.md), [PHASE1_VERIFICATION.md](PHASE1_VERIFICATION.md), `AEGIS-Phase-1-Reports.pdf` | Companies and roles |
| [STAGING_ACCEPTANCE.md](STAGING_ACCEPTANCE.md) | 26 December: first staging version. Its configuration traps still hold |
| [STAGE_2_2_DESIGN.md](STAGE_2_2_DESIGN.md) | Design of Stage 2.2; the rules as built are in TELEMETRY_INVESTIGATIONS.md |
| [40_HOUR_EXECUTION_TRACKER.md](40_HOUR_EXECUTION_TRACKER.md) | Work and proofs per stage |
| [results/stage3](results/stage3), [benchmarks/](benchmarks/README.md) | Reports of live runs, checksums of sealed scenarios. Never edited |
