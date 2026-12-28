# Staging: accepted database version and known issues

> **History.** This page describes the first staging version of 26 December 2026. Staging has run `797153c` (Stage 2.1) since 27 December: [record](milestones/STAGE_2_1_FINAL_VERIFICATION.md). The next release: [checklist](STAGING_RELEASE_CHECKLIST.md). The two-server limitation and the configuration traps below still hold.

Date: 26 December 2026. Applies to **staging only**. This is not a production approval. When this was written, nothing was deployed.

| Item | Value |
|---|---|
| Deployment candidate | `3f8cfd89b5fa3ee28ef7f2970cfcf3a6d7dba72e`, branch `staging` |
| Database | PostgreSQL 18.7, separate Neon project `aegis-staging`, accepted by the project owner |
| Evidence | Temporary local PostgreSQL 18.7: 16 of 16 migration and start-up checks, 525 of 526 backend tests |

## Known test issue: `test_connections_are_reused`

`backend/tests/test_db_pool.py` allows 3 database connections and often sees 4.

| Repeated alone, 20 times | Passed | Failed |
|---|---|---|
| PostgreSQL 18.7 | 3 | 17 |
| PostgreSQL 16.16 | 1 | 19 |

- **Cause:** the pool opens 3 connections at the start. A request that arrives before they are ready makes it open a fourth. The pool allows 8.
- **Effect:** none seen. 500 reads never used more than 4 connections.
- **Status:** open. The test is unchanged: not removed, skipped or loosened. A correction needs its own approval. *Later: corrected in `2875eea` (Stage 2.2). The test now waits until the pool is ready; its limit did not change.*

## Known limitation: two API servers starting at the same time

- **What happens:** if two servers start together on a database that still needs migrations, one can stop with a duplicate error (`UniqueViolation`). Seen in 2 of 3 tries with real servers.
- **Data:** stayed correct in all 20 repeated migration tests. The stopped server started normally the next time.
- **Rule for staging:** exactly **one** API instance, no scaling.
- **Status:** open. A lock around the migrations would solve it, but is a code change that needs approval.

## Configuration traps

| Mistake | What happens | Rule |
|---|---|---|
| `DATABASE_URL` pasted with quotes around it | The start fails and the log shows the whole address, **password included** | Paste only the address, starting with `postgresql://`. If it happens, change the database password |
| The live address used by mistake | The migrations change the live database at once | The part that starts with `ep-` must differ from the live one |
| `BACKEND_URL` missing in the Vercel project | The website runs without login and without the database | Set it before the first build; it is fixed at build time |
