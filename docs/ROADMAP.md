# AEGIS roadmap: six stages

The stages and their order are fixed. Details and dates of the work are in [40_HOUR_EXECUTION_TRACKER.md](40_HOUR_EXECUTION_TRACKER.md).

| Stage | Name | Status on 28 December 2026 |
|---|---|---|
| 1 | Core Platform | Built. Production runs an older version without companies (`adb2a26`). The version with companies runs on staging and was checked there, signed in, with Stage 2.1. |
| 2.1 | Better Data Collection | Passed staging validation (110 of 110 checks, commit `797153c`). Not in production. [Milestone record](milestones/STAGE_2_1_FINAL_VERIFICATION.md) |
| 2.2 | Investigation Intelligence | Accepted by the owner on 28 December 2026 at commit `f4e5cca`, with one known limitation: benchmark scenario S05 (paused database) missed its target. Built and verified locally, not deployed. [Milestone record](milestones/STAGE_2_2_IMPLEMENTATION.md) |
| 2.3 | AI Investigation | Started on 28 December 2026 by decision of the owner, after it had been deferred. First part: the [AI agent](AI_AGENT.md) as a second opinion next to the rules. Not accepted yet. |
| 3 | Remediation and Recovery | Accepted by the owner on 28 December 2026 at commit `d25d134`, with the known limits in its record. Built and tested locally. One action (restart a service) can be executed, only in the isolated test shop. Not deployed. [Milestone record](milestones/STAGE_3_IMPLEMENTATION.md) |
| 4 | Production Readiness | Not started |

A stage starts only after the stage before it is accepted. One exception, decided by the owner on 28 December 2026: Stage 3 starts while Stage 2.3 is deferred.

The next release: [STAGING_RELEASE_CHECKLIST.md](STAGING_RELEASE_CHECKLIST.md).
