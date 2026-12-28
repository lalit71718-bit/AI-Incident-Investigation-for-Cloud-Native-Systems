# Repository audit, 28 December 2026

Audit of documents, branches and deployment settings after the acceptance of Stage 3. Only documents and comments in `.env.example` were changed. No code, migration, test or benchmark result was touched.

## Baseline

- Branch `stage-3-remediation`, accepted version `d25d134`, acceptance record `6be8699`.
- The accepted commits of all stages are in its history: `797153c` (2.1), `f4e5cca` (2.2), `d25d134` (3). Nothing was reset, squashed or rewritten.
- The investigation engine of Stage 2.2 is the same as at `f4e5cca`.

## Documents: found and corrected

| Kind | Where | Problem | Now |
|---|---|---|---|
| Outdated | `README.md` | Described mainly the Gemini version; 690 tests; a completion percentage of 13 December; no roadmap, migrations or contributors; commands only for Windows | Written again |
| Contradictory | `README.md` | Said that telemetry is not used by investigations, and that CI runs on every push | Corrected |
| Outdated | `TELEMETRY.md` | "Investigations do not use this telemetry yet" | Corrected |
| Outdated | `DEPLOYMENT.md` | Only the first deployment; no staging; asked for a `BACKEND_URL` without limiting it to Production | Present state and a warning added |
| Outdated | `STAGING_ACCEPTANCE.md` | "Nothing is deployed yet"; a corrected test still shown as open | Marked as history, note added |
| Outdated | `ROADMAP.md`, execution tracker | Signed-in staging checks shown as open | Shown as done with Stage 2.1 |
| Outdated | `LEAST_PRIVILEGE.md`, `INTEGRATION_EFFORT.md` | Written before the intake and the repair existed | Corrected or dated |
| Outdated | `REQUIREMENTS_PROGRESS.md` | Percentages before Stages 2.1 to 3 | Marked as history; numbers unchanged |
| Outdated | `backend/README.md` | "Never changes a system"; Windows only; parts missing | Corrected |
| Wrong | `harness/README.md` | Said that collected incidents are ignored by git; contained a private folder name | Corrected |
| Wrong | `lab/README.md` | Said that the repair demo can run for 90 minutes. The storage limit of 100 MB is reached after about 38, which is the length of one demo | Measured, limits raised in the command |
| Missing | `.env.example` | `DATABASE_URL` and five other settings that the code reads | Added with their defaults |
| Missing | | No overview of documents, addresses of the backend, or release steps | [README.md](README.md), [API.md](API.md), [STAGING_RELEASE_CHECKLIST.md](STAGING_RELEASE_CHECKLIST.md) |
| Duplicated | Setup in three documents | Each with other commands | The main README is the only full version; the others link to it or are being replaced on the other branch |

## Documents: still open

| File | Problem | Owner |
|---|---|---|
| `CONTRIBUTION.md`, `PROVENANCE_AND_LIMITATIONS.md`, `JUDGE_GUIDE.md` | "Nothing is executed" and older statements. Already corrected on `feature/b-demo-docs`, so not changed here | Website owner, by the merge |
| `CONTRIBUTION.md` | Still has withdrawn accuracy numbers (20% and 10%), also on that branch | Website owner |
| `DEMO_SCRIPT.md` | Its new version was partly written before the repair pages could be seen | Website owner |
| `harness/browser/README.md` | Does not list the part `remediation` | Website owner |
| License | The repository is public and has no license file, so others have no right to use the code | Both |

## Branches

| Branch | Commit | State |
|---|---|---|
| `main` | `adb2a26` | Production. In the history of all others |
| `staging` | `797153c` | Stage 2.1. 21 commits after `main` |
| `claude/inspiring-bell-fq1dtu` | `f4e5cca` | Stage 2.2 |
| `feature/b-demo-docs` | `65053ef`, still in work | 10 commits after `f4e5cca`, 27 files: pages, screenshots, demo, documents. No backend, lab or migration change |
| `stage-3-remediation` | after `6be8699` | Stage 3 and this audit. **Not on GitHub** |

There are no tags, open pull requests or protected branches. The conflicts between the last two branches, a proposal for each, the owners and the merge order are in the [release checklist](STAGING_RELEASE_CHECKLIST.md#2-bring-the-branches-together). Nothing was merged.

## How the new README was checked

In a fresh copy on Linux: installation, database, backend and website were started with the commands of the README. An account, a company and a connection were created, and `lab/check.py` passed. 1138 backend tests on PostgreSQL 16.16, 84 benchmark-tool tests, page logic, harness tests, types and secret scan passed. All links between documents were checked by a script.

**Not checked:** the Windows and macOS commands on such computers. The image of the test shop came from an earlier build, because downloads inside Docker builds are blocked where the check ran. The build, the browser and the end-to-end checks were not repeated, since no code changed.
