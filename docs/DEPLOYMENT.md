# Deployment: Vercel (website), Render (backend), Neon (database)

**For the next release use the [staging release checklist](STAGING_RELEASE_CHECKLIST.md).** This page explains how the services are set up.

| | Production | Staging |
|---|---|---|
| Runs | `main`, `adb2a26`: Stage 1 without companies | `staging`, `797153c`: Stage 2.1 |
| Backend | <https://aegis-api-gry6.onrender.com>, deploys after every push to `main` | <https://aegis-api-staging.onrender.com>, deployed by hand |
| Website | <https://aegis-incident-investigation.vercel.app> | [two addresses](milestones/STAGE_2_1_FINAL_VERIFICATION.md#c-deployment-record) |

Stages 2.2 and 3 are deployed nowhere. **A push to `main` is a production release**, and the backend changes the database by itself when it starts.

## First deployment, 11 December 2026

Web: https://aegis-incident-investigation.vercel.app (Vercel). API: https://aegis-api-gry6.onrender.com (Render, Docker, free). Database: Neon free PostgreSQL. Checked from outside after deploy: health OK, fixtures served from the database, a real Gemini run through the Vercel address (gemini-2.5-flash, no ground truth or unredacted secrets in the response), evaluation run blocked (403). Not checked: a long idle period, load from many visitors, the daily cap on the live site. The Gemini key and database string live only in Render's settings; no keys are in the repo.

## Shape

Browser -> Vercel (Next.js, same origin) -> `/api/*` rewritten to the Render FastAPI service -> external PostgreSQL (Neon free tier; a Render account allows only one free database). Telemetry does not go through Vercel: collectors send it directly to the backend. Gemini is called only from the API server, with the key in Render's environment settings.

## What protects a public site

Set by `render.yaml` (`AEGIS_PUBLIC=1`), tested in `backend/tests/test_public.py`:

| Control | Default | Why |
|---|---|---|
| Per-visitor rate limit on investigations | 6 per minute | one visitor cannot loop the model |
| Global rate limit on investigations | 30 per minute | holds even if a visitor forges the forwarding header |
| Daily Gemini cap (counted in the database) | 100 per UTC day | protects the free quota. Runs with pasted text and every request for a [second opinion](GEMINI_SECOND_OPINION.md) count, repeated ones too; after it, runs are offline and labelled "daily Gemini limit reached", and no second opinion can be asked |
| Evaluation run disabled | on | it makes many model calls; run it locally |
| Request body limit | 256 KB | no huge pastes |
| Login required for every API call except health and sign-in | on (`AEGIS_REQUIRE_AUTH=1`) | strangers cannot use the model or write to the database without an account |
| Login throttling | 10 per minute per visitor, 5 per email and 60 for all visitors together. A refused attempt counts for none of them, so one visitor cannot use up the shared limit | password guessing |
| Redaction before model and before the browser | always | secrets in pasted text |

Login: email and password accounts (salted scrypt hashes, server-side sessions, HttpOnly cookies). Anyone can create an account, so login identifies users and audit entries but does not restrict who may use the demo. An optional shared demo account is created at start-up when `AEGIS_DEMO_EMAIL` and `AEGIS_DEMO_PASSWORD` are set in Render's settings (never in the repository).

Limits: no password reset, email verification or multi-factor authentication; rate-limit windows are in memory (reset on restart), and per-visitor keys can be forged, so the global limit is the real guard. Pasted text is stored in the database and sent to Gemini free tier; the form says so.

## Steps (owner)

0. **Neon** (https://neon.tech): create a project and copy its **direct** (not pooled) connection string. Do not paste it in chat or into the repo.
1. **Render** (https://render.com): sign in with GitHub, **New > Blueprint**, pick this repository, apply `render.yaml`. When asked for `DATABASE_URL`, paste the Neon string; when asked for `GEMINI_API_KEY`, paste your key (the Render dashboard, not the repo). Wait until `aegis-api` is live and open `https://<name>.onrender.com/api/health`: it should show `{"ok":true}`.
2. **Vercel** (https://vercel.com): sign in with GitHub, **Add New > Project**, import this repository (framework Next.js, root directory is the repo root). Under Environment Variables add `BACKEND_URL` = the Render URL (no trailing slash) **for Production only**, or previews of every branch use the production backend. Optionally `NEXT_PUBLIC_REPO_URL`. Deploy.
3. Open the Vercel URL, run an investigation on a fixture, then check the Render logs. The result should show "GEMINI" mode, not "OFFLINE".
4. If `BACKEND_URL` is changed later, redeploy on Vercel: rewrites are fixed at build time.

## Things to know before the finale

- Render's free web service sleeps after inactivity and takes about a minute to wake: open the site a few minutes before presenting.
- Free tiers change; check Neon's and Render's current free terms before the demo date.
- Free-tier Gemini inputs may be used by Google to improve products. Only synthetic or demo-app data should be used in public.
- Without `BACKEND_URL` the site still runs on the built-in Next.js handlers, but on Vercel the file store is not persistent, so use the Render backend for anything beyond a look.

## Companies (migration 007)

Staging has this migration; production does not have it yet. All migrations: [checklist](STAGING_RELEASE_CHECKLIST.md#migrations).

- **Back up first.** The first start after this update labels every stored record with a company. Make a Neon branch of the database before deploying.
- Everything stored before goes into one private **Original workspace**. Its owner is the oldest account, leaving out the shared demo account if there is another. Everyone else creates a company, or is invited, at the next sign-in.
- The older API version cannot store alerts or investigations in an upgraded database. To go back, restore the backup as well.
- An alert with the key of a telemetry connection opens an incident in the company of that key. The older server-wide token still opens it in the Original workspace.
- With login switched off (local development) everyone works in the Original workspace. Never switch login off on a public server.
- The daily Gemini limit is still shared by all companies.

## Speed

- **Sleeping server.** The free Render instance sleeps after about 15 minutes without visitors. `.github/workflows/keep-awake.yml` pings it every 10 minutes, but GitHub may start scheduled jobs late, so open the site before presenting. A paid instance does not sleep; delete the workflow if you move to one. The landing page and the sign-in form also wake the server while the visitor reads.
- **Distant database.** On 25 December 2026 one session lookup on the live site added about 1.6 s, because every request opened a new database connection. Connections are now pooled and the number of round trips is reduced (`backend/app/db.py`). To gain more, create the Neon project in the same region as the Render service (`render.yaml` sets none, so Render uses its default; production runs in Oregon, staging in Singapore).
- `/api/health` no longer touches the database: the host calls it all the time, which would keep a serverless database awake and use up its free hours. Start-up still fails if the database is unreachable.

## Alert webhook (optional)

A company needs no setting: its alerting tool sends the key of a telemetry connection as bearer token ([how](RELEASE_STORY.md#how-each-part-works)). For the older way into the Original workspace, leave `AEGIS_WEBHOOK_TOKEN` unset and that way is closed. To enable it, add the variable under the Render service's **Environment** tab and give the same value to the alerting tool.

## Invitation emails (optional)

Without these settings, the person who invites gets a link and sends it. With them, AEGIS also sends an email with the company, the role and the link. Free Render servers cannot use the usual email ports, so it goes through the web API of [Brevo](https://www.brevo.com).

1. In Brevo, confirm a sender address and create an API key.
2. In Render, under **Environment**, set `AEGIS_MAIL_KEY` (the key), `AEGIS_MAIL_FROM` (the confirmed address) and `AEGIS_WEB_URL` (the address of the website).

Staging and the live site have separate settings. For staging, set the three on the service `aegis-api-staging`, with `AEGIS_WEB_URL=https://[STAGING-VERCEL-DOMAIN]`: the address where the staging website is opened, without a path. A wrong address sends people to the wrong site, where their link is not known. If the staging website is behind the Vercel login, only people with access to the Vercel team can open the link.

On the page **Company**, each invitation shows its status (waiting, expired, accepted, declined, withdrawn). **Resend** makes a new link, valid for 7 days again; the old link stops working. Whether an email arrived is shown only in Brevo.

Limits per day: 3 emails to one address, 20 from one account, 100 together (`AEGIS_MAIL_PER_DAY`). They are kept in memory and start again after a restart. Brevo sees the invited address and the private link, and may count opens and clicks. Without an own domain, emails can land in the spam folder.

The same settings send the alerts about incidents, at most 150 a day (`AEGIS_ALERT_MAIL_PER_DAY`). See [MONITORING.md](MONITORING.md).

## Login settings (Render)

`AEGIS_REQUIRE_AUTH=1` is in `render.yaml`; a public deployment requires login by default even without it. If the service was created before this setting existed, run **Manual sync** on the blueprint or add the variable under the service's **Environment** tab. Optional: `AEGIS_DEMO_EMAIL` and `AEGIS_DEMO_PASSWORD` for a shared reviewer account. No Vercel change is needed beyond a redeploy, which happens automatically on push.
