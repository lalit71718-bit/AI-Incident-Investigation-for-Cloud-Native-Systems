# AEGIS: Cloud-Native AI Incident Investigation

Landing page for team 404BRAIN's CODERED'26 project (NTT DATA, AI Incident Investigation for Cloud-Native Systems).
The investigation workbench is at `/dashboard`. This is a hackathon prototype: it proposes dry-run actions only and never changes a system.

## Run it

```bash
npm install
npm run dev      # http://localhost:3000
npm run build    # production build
npm run typecheck
```

## Where Gemini is used (honest status)

| Feature | Model | Status |
|---|---|---|
| Root-cause hypotheses (`lib/investigate.ts`): one structured JSON prompt over redacted telemetry, each claim must cite item ids | `GEMINI_MODEL` (default `gemini-2.5-flash`) | Coded; **not yet run with a real key** |
| Raw-log baseline for evaluation (`lib/baseline.ts`): one plain-text prompt, no ids, no verifier | same `GEMINI_MODEL` | Coded; not yet run with a real key |

Without `GEMINI_API_KEY` the workbench runs a transparent offline rule-based analyzer and labels the result "OFFLINE RULES · NO MODEL". There are no Gemini tool calls or ADK agents yet; they are planned (see `../REQUIREMENTS_PROGRESS.md`). The key is read only in server route code and never sent to the browser. Free-tier Gemini API inputs may be used by Google to improve products: only team-generated, redacted telemetry is ever sent, never client or employer data.

## Stack

Next.js (App Router), React, TypeScript, Tailwind CSS 4, Three.js (custom GLSL hero shader and the 3D sentinel), GSAP ScrollTrigger.

## Structure

| File | What it is |
|---|---|
| `components/HeroShader.tsx` | Procedural liquid-metal GLSL shader. Colors, fold shape and glow are in the fragment shader at the top of the file |
| `components/Hero.tsx` | Hero, triptych cards, headline |
| `components/Navbar.tsx` | Blurred header that switches palette over dark and light sections |
| `components/Overview.tsx`, `CapabilityMarquee.tsx` | Problem section and draggable pill rows |
| `components/ShutterDivider.tsx` | GSAP venetian-blind transition |
| `components/FeatureGrid.tsx` | The four capability cards |
| `components/GlassCarousel.tsx` | Evaluation carousel with detail dialogs |
| `components/PipelineSection.tsx`, `Sentinel3D.tsx` | Workflow stepper and 3D sentinel |
| `components/GovernanceFooter.tsx` | Scope boundaries, feedback form, footer |

## Fault harness and evaluation

`harness/README.md` describes the 12-fault catalog for the OpenTelemetry Demo. `npm run harness:test` runs its offline self-tests. Nothing has been run against a live demo yet (Docker is not installed on the dev machine).

## Deploy (Vercel + Render)

`render.yaml` defines the API and PostgreSQL on Render; the Next.js app goes on Vercel with `BACKEND_URL` pointing at the API. A public deployment turns on rate limits, a daily Gemini cap and disables the evaluation run. Steps and limits are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

**Live prototype:** https://aegis-incident-investigation.vercel.app (API on Render, database on Neon free tier). It is a prototype with synthetic fixtures and dry-run actions only; do not paste real or confidential data. The free API sleeps when idle, so the first request can take about a minute.

## Configuration

Copy `.env.example` to `.env.local` and set:

- `NEXT_PUBLIC_REPO_URL`: link for the GitHub button
- `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_PRICE_IN_PER_M`, `GEMINI_PRICE_OUT_PER_M`: server-side only, see `.env.example` (put them in `.env.local`, which is git-ignored)
- `NEXT_PUBLIC_FEEDBACK_URL`: optional endpoint for the feedback form. Without it, feedback stays in the visitor's browser

## Honesty rules for this page

- Evaluation numbers show "pending" until the evaluation script has produced them.
- The evidence sample and the workflow preview are labelled as illustrations.
- The prototype is not described as autonomous or production-ready.
