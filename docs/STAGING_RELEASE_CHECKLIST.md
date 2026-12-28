# Release checklist: Stages 2.2 and 3 on staging

Written on 28 December 2026 for the accepted version of Stage 3 (`d25d134`, branch `stage-3-remediation`). **Nothing here is approved or done unless it is ticked.** Pushing, merging, deploying and every change of a setting need the project owner's approval. Production is not part of this release.

The settings were read on 28 December 2026 in Render, Vercel and GitHub. Values of secrets were not read. Neon could not be read; statements about it come from the [Stage 2.1 record](milestones/STAGE_2_1_FINAL_VERIFICATION.md).

## Where things stand

| | Production | Staging |
|---|---|---|
| Branch and commit | `main`, `adb2a26` (Stage 1) | `staging`, `797153c` (Stage 2.1) |
| Backend on Render | `aegis-api`, Oregon. **Deploys by itself after every push to `main`** | `aegis-api-staging`, Singapore. Deployed by hand only, one instance |
| Website on Vercel | Project `aegis-incident-investigation` | Project `aegis-staging`. A build guard allows only `797153c` |
| Database on Neon | Its own project. The code has migrations 001 to 006 | Project `aegis-staging`, PostgreSQL 18.7, migrations 001 to 009 |
| Previews | **Built for every pushed branch, with the production value of `BACKEND_URL`** | The guard stops every other branch, so these builds are shown as failed |

Two consequences:

- **A push of any branch makes a preview that talks to the production backend.** It is behind a Vercel login, but whoever opens it works on production data.
- **A merge into `main` is a production release.** The backend would start at once and apply migrations 007 to 012 to the production database.

## 1. Separate production from previews

- [ ] Vercel, project `aegis-incident-investigation`: limit `BACKEND_URL` to **Production**
- [ ] In the same project, switch off builds for branches other than `main`, **or** accept that previews without `BACKEND_URL` run alone with samples, without login
- [ ] Delete old previews of this project, or keep them behind the Vercel login. A build keeps the address it was built with
- [ ] Vercel, project `aegis-staging`: `BACKEND_URL` is the staging backend and not the production one
- [ ] GitHub: protect `main` and `staging`: pull request, one review, passed checks, no force-push. None of the branches is protected today
- [ ] Render, `aegis-api`: consider switching off automatic deployment until a production release is planned

Check: push a branch, open its preview, and confirm that it does not reach the production backend.

## 2. Bring the branches together

`stage-3-remediation` and `feature/b-demo-docs` both begin at `f4e5cca`. They differ in 3 places that Git cannot join: `README.md`, `docs/DEMO_SCRIPT.md`, `harness/browser/check.mjs`.

| Order | Step | Owner |
|---|---|---|
| 1 | Section 1 is done | Project owner |
| 2 | Push `stage-3-remediation` as a new branch, unchanged | Project owner approves |
| 3 | Merge `stage-3-remediation` **into** `feature/b-demo-docs`, solve the conflicts there, review together | Both |
| 4 | All tests of section 6 on the joined commit | Backend: project owner. Pages: website owner |
| 5 | Pull request to `staging`. No squash and no rebase, so that the milestone commits stay | Both review |
| 6 | Tag the accepted commits, for example `stage-3-accepted` at `d25d134` | Project owner |

`main` stays untouched. How to solve each conflict:

| File | Proposal | Who decides |
|---|---|---|
| `README.md` | Take the version of `stage-3-remediation`. Add from the other branch: its screenshots of the Workbench, the script `harness/demo/demo.sh`, and any sentence its author wants to keep | Both |
| `docs/DEMO_SCRIPT.md` | Keep the new structure of `feature/b-demo-docs`. Join its "Feature 6" with the Stage 3 section, which has the real button names. Replace the branch name in the `git clone` commands | Website owner |
| `harness/browser/check.mjs` | Keep both parts: `pages` and `remediation`. Only the usage line differs | Website owner |

**Must be changed in `feature/b-demo-docs` before the demo:** its script starts AEGIS and the shop without the settings and the agent of the repair demo, and its fault ends by itself after two minutes. With it, step 8 of the mentor demo (dry run, restart, recovery check) cannot be shown. Use the [remediation demo](../lab/README.md#remediation-demo), or let the script do its steps.

## 3. Secrets and settings of staging

- [ ] Render, `aegis-api-staging`: `DATABASE_URL` is the **staging** address. The part that begins with `ep-` differs from production
- [ ] `AEGIS_PUBLIC=1` and `AEGIS_REQUIRE_AUTH=1` are set
- [ ] **No** `AEGIS_DEMO_CONTROL_…` setting. Then nothing can be executed there
- [ ] Decide on `GEMINI_API_KEY`. Without it, pasted text is answered by offline rules, as in Stage 2.1
- [ ] `AEGIS_TELEMETRY_TOTAL_MB` (400) and `AEGIS_SNAPSHOT_TOTAL_MB` (40) together fit into the database plan
- [ ] No value is copied into chat, a document or the repository. See the [configuration traps](STAGING_ACCEPTANCE.md#configuration-traps)
- [ ] `node harness/secret-scan.mjs --history` passes

## 4. Backup

- [ ] Make a Neon branch or another backup of the staging database directly before the release. Note its name and time
- [ ] Note the row counts of `incidents`, `investigations`, `audit_log` and `telemetry_records`
- [ ] Test the backup: connect to it and read these counts
- [ ] Both people have the Git bundle of the accepted version

## Migrations

The backend applies missing migrations by itself at its start, all in one transaction. If one fails, the old state stays and the new backend does not start.

| Migration | Adds | Changes existing rows? | Going back |
|---|---|---|---|
| 007 companies | Companies, roles, invitations; the company of each record | **Yes.** Every stored incident, investigation, decision and audit entry of an incident goes to the "Original workspace". Its owner is the oldest account | **Only with the backup.** The version before cannot store alerts or investigations afterwards |
| 008 telemetry | Telemetry tables | No | Run the version before. By hand: [TELEMETRY.md](TELEMETRY.md#database-changes-and-how-to-undo-them) |
| 009 telemetry limits | Exact storage count, record sizes | Only telemetry tables | As 008 |
| 010 investigation | Time and environment of an incident, saved evidence, links, limits of runs | No | Run the version before. By hand: `rollback/010_remove.sql` |
| 011 related incidents | More columns of the links | No | As 010: `rollback/011_remove.sql` |
| 012 remediation | Three tables for requests, runs and recovery checks | No | As 010: `rollback/012_remove.sql`. Run it before 011 and 010 |
| 015 second opinions | One table for the opinions of Gemini | No | As 010: `rollback/015_remove.sql` |

- **Staging** has 001 to 009, so this release applies **010, 011 and 012**.
- **Production** has 001 to 006, so a later release would apply **007 to 012**. It needs its own plan, a backup and a test with a copy of the production database.
- Tested with new databases and upgrades on PostgreSQL 16.16 and 18.7, locally. **Not tested on Neon.**
- **015 came after the release of 28 December 2026.** A merge of it into `main` applies it to production at once: make a backup first. Tested on PostgreSQL 16, locally.
- The scripts for going back delete data. Normally they are not needed.

Before the release:

- [ ] Review 010 to 012 once more, by both
- [ ] Try the upgrade on a **copy** of the staging database: start the new backend once, then compare the row counts
- [ ] Only one instance starts. Two at the same time can fail with a duplicate error

## 5. Deploy, in this order

- [ ] The tested commit is on `staging`, and its hash is written here: `________`
- [ ] Backup done
- [ ] Render: deploy exactly this commit by hand. Keep one instance
- [ ] The log shows a normal start without an error. `schema_migrations` has 12 rows
- [ ] Vercel `aegis-staging`: change the build guard from `797153c` to the new commit, then build a **Preview**
- [ ] The main staging address showed `6d612da` at the last check. Decide whether it follows now

The backend goes first: the new pages need its new addresses.

## 6. Checks before the release, on the joined commit

- [ ] All backend tests on PostgreSQL 16 and 18.7
- [ ] Types, build, page logic, harness, benchmark tools, secret scan
- [ ] Browser checks with all parts: `roles data phone pages flow decisions remediation storage`
- [ ] End-to-end check
- [ ] GitHub Actions passes on the pull request. It has never run with Stages 2.1 to 3
- [ ] Every failed or unstable test is written down. Known: "the second person is refused…" can fail because of its timing

A trial merge on 28 December, thrown away afterwards, passed types, page logic, harness tests and the build. It used `6b5053e`; that branch has moved to `65053ef` since then (demo script only), with the same three conflicts. The browser and backend tests were **not** run on it.

## 7. Health and smoke tests after the release

Use invented companies and data only.

| # | Check | Expected |
|---|---|---|
| 1 | `GET /api/health`, directly at the backend (the website does not pass it on) | `{"ok":true}`. This does not prove that the database answers |
| 2 | `GET /api/auth/me` without login | `authRequired` is true |
| 3 | `GET /api/incidents/x/runs` without login | 401 |
| 4 | Sign in with an old staging account | Its company and incidents are still there |
| 5 | Two companies | Neither sees an incident, telemetry or a request of the other |
| 6 | New connection key, test shop, `lab/check.py` | All lines pass |
| 7 | Report an incident with a known fault and investigate it | Suspected cause, impact and evidence; the checksum is correct |
| 8 | Healthy period | No cause is named |
| 9 | Request, approve, dry run | The dry run says that no test shop is connected, and **Execute is refused** |
| 10 | Developer and auditor | Cannot approve; the refused attempt is in the audit log |
| 11 | Telemetry page | Storage and limits are shown |
| 12 | Render log and memory for one hour | No server error, below 512 MB |
| 13 | Time of one investigation | Written down. Neon was never measured |

## 8. Going back

| Situation | Do |
|---|---|
| The new backend does not start | The migrations were not applied. Deploy `797153c` again and read the log |
| It starts but works wrongly | Deploy `797153c` again. It ignores the tables of 010 to 012. New investigations of stored telemetry stay in the database but are not shown |
| The website is wrong | Use the Preview of `797153c` again |
| Data is damaged | Stop the backend, restore the backup, deploy `797153c` |

- [ ] Before the release, one person is named who decides about going back
- [ ] Try the way back once on the copy of the database

## Known and accepted for staging

- The shared sign-in limit (60 per minute) can still be used up by somebody who calls the API directly and invents visitor addresses ([limitations](../README.md#limitations)).
- The benchmark limitation S05.
- `/docs` and `/openapi.json` can be read without a login.
- Free servers sleep. The first request can take about a minute.
