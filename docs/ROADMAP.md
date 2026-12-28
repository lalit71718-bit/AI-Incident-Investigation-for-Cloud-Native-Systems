# AEGIS roadmap: six stages

The stages and their order are fixed. Details and dates of the work are in [40_HOUR_EXECUTION_TRACKER.md](40_HOUR_EXECUTION_TRACKER.md).

| Stage | Name | Status on 28 December 2026 |
|---|---|---|
| 1 | Core Platform | Built and running on staging. The signed-in acceptance checks on staging are still open. |
| 2.1 | Better Data Collection | Passed staging validation (110 of 110 checks, commit `797153c`). Not in production. [Milestone record](milestones/STAGE_2_1_FINAL_VERIFICATION.md) |
| 2.2 | Investigation Intelligence | Built and verified locally, not deployed. Not accepted yet: one benchmark target was missed. [Milestone record](milestones/STAGE_2_2_IMPLEMENTATION.md) |
| 2.3 | AI Investigation | Not started as a stage. Stage 1 already has a Gemini investigation; its accuracy on real faults is low. |
| 3 | Remediation and Recovery | Not started. Actions are dry-run text only. |
| 4 | Production Readiness | Not started |

A stage starts only after the stage before it is accepted.
