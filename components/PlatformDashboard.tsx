import Link from "next/link";
import { Logo } from "./Logo";
import { LogoutButton } from "./LogoutButton";
import { OrgSwitcher } from "./OrgSwitcher";
import { SetupHint } from "./SetupHint";
import { DashboardNow, type NowIncident, type NowMonitoring } from "./DashboardNow";
import type { Org, OrgRef } from "@/lib/session";

export type Level = "verified" | "tested" | "partial" | "not-established";
export type Platform = {
  headline: string;
  accuracy: {
    level: string; label: string; detail: string; scored: number; planned: number; top1: number; top3: number; baselineTop3: number;
    minScenarios: number; targetTop3Percent: number; rule: string; source: string;
    rows: { faultId: string; truth: string; aegis: string[]; aegisRank: number | null }[];
  };
  verification: { modelHypotheses: number; fullyVerified: number; unsupported: number; rate: number | null; scope: string };
  runs: { total: number; modelRuns: number; failedRuns: number; retries: number };
  assessments: { area: string; level: string; levelLabel: string; evidence: string; doc: string }[];
  levels: Record<Level, string>;
  completion: { percent: number; asOf: string; source: string; rule: string };
};

const REPO = process.env.NEXT_PUBLIC_REPO_URL || "https://github.com/lalit71718-bit/AI-Incident-Investigation-for-Cloud-Native-Systems";

// Evidence level of one area. The shape of the badge tells the level even without colour.
function LevelBadge({ level, label }: { level: string; label: string }) {
  const style: Record<string, string> = {
    verified: "badge-good", tested: "", partial: "badge-warn", low: "badge-bad", moderate: "badge-warn", "meets-target": "badge-good", "not-established": "!border-dashed !bg-transparent",
  };
  const mark: Record<string, string> = { verified: "✓ ", tested: "● ", partial: "◐ ", "not-established": "○ " };
  return <span className={`badge ${style[level] ?? "badge-warn"}`}>{(mark[level] ?? "◐ ") + label}</span>;
}

const SCALE = [
  { key: "not-established", label: "Not known yet" },
  { key: "low", label: "Low" },
  { key: "moderate", label: "Medium" },
  { key: "meets-target", label: "Goal reached" },
];

type Company = { org?: Org | null; orgs?: OrgRef[] };

export function AppHeader({ active, user, org = null, orgs = [] }: { active: "dashboard" | "workbench" | "telemetry" | "monitoring" | "company" | "start"; user: { name: string; email: string } | null } & Company) {
  const link = (on: boolean) => `border-b-2 px-2 py-4 text-[13px] sm:px-3 sm:text-sm transition-colors ${on ? "border-[#a3197f] font-semibold text-[#111827]" : "border-transparent font-medium text-[rgba(17,24,39,0.68)] hover:text-[#111827]"}`;
  return (
    <>
    <header className="border-b border-[rgba(17,24,39,0.09)] bg-white">
      <div className="mx-auto flex max-w-[1400px] flex-wrap items-center justify-between gap-x-3 px-5 md:px-8">
        <div className="flex min-w-0 flex-wrap items-center gap-x-6">
          <Link href="/" aria-label="AEGIS landing page" className="py-3"><Logo /></Link>
          <nav aria-label="Platform" className="no-scrollbar -mx-2 sm:-mx-3 flex max-w-[calc(100%+1.5rem)] overflow-x-auto">
            <Link href="/dashboard" className={link(active === "dashboard")} aria-current={active === "dashboard" ? "page" : undefined}>Dashboard</Link>
            <Link href="/workbench" className={link(active === "workbench")} aria-current={active === "workbench" ? "page" : undefined}>Workbench</Link>
            <Link href="/telemetry" className={link(active === "telemetry")} aria-current={active === "telemetry" ? "page" : undefined}>Telemetry</Link>
            {org && <Link href="/monitoring" className={link(active === "monitoring")} aria-current={active === "monitoring" ? "page" : undefined}>Monitoring</Link>}
            {org && <Link href="/company" className={link(active === "company")} aria-current={active === "company" ? "page" : undefined}>Company</Link>}
          </nav>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-3 py-2">
          <OrgSwitcher org={org} orgs={orgs} />
          {user && <span className="hidden text-xs text-[rgba(17,24,39,0.68)] lg:inline" title={user.email}>Signed in as <strong>{user.name}</strong></span>}
          {user && <LogoutButton />}
        </div>
      </div>
    </header>
    {org && active !== "start" && <SetupHint key={org.id} orgId={org.id} />}
    </>
  );
}

function Tile({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="panel p-5">
      <p className="text-sm text-[rgba(17,24,39,0.68)]">{label}</p>
      <p className="font-display mt-1.5 text-2xl">{value}</p>
      <p className="mt-1 text-xs text-[rgba(17,24,39,0.68)]">{sub}</p>
    </div>
  );
}

export function PlatformDashboard({ user, platform, notice, org, orgs, incidents = null, monitoring = null, now = 0 }: Company & { incidents?: NowIncident[] | null; monitoring?: NowMonitoring | null; now?: number; user: { name: string; email: string } | null; platform: Platform | null; notice?: string }) {
  const first = user?.name?.split(" ")[0];
  return (
    <div className="surface-cream min-h-screen text-[#111827]">
      <AppHeader active="dashboard" user={user} org={org} orgs={orgs} />
      <main className="mx-auto max-w-[1200px] space-y-6 px-5 py-8 md:px-8">
        <section className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h1 className="font-display text-2xl md:text-[28px]">{org ? org.name : first ? `Welcome, ${first}.` : "Welcome."}</h1>
            <p className="mt-2 max-w-2xl text-sm text-[rgba(17,24,39,0.68)]">
              {org ? "What is happening in your app, and how far you can trust AEGIS." : "How far you can trust AEGIS today, with test results."}
            </p>
          </div>
          <Link href="/workbench" className="btn-primary text-sm">Open the Workbench</Link>
        </section>

        {notice && <p role="status" className="panel px-4 py-3 text-sm">{notice}</p>}

        {org && (incidents || monitoring) && <DashboardNow incidents={incidents} monitoring={monitoring} now={now} />}

        {platform && (
          <>
            <section aria-labelledby="conf" className="panel p-6 md:p-8">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="max-w-2xl">
                  <h2 id="conf" className="font-display text-xl">Can you trust AEGIS?</h2>
                  <p className="mt-2 text-sm font-semibold">{platform.headline}</p>
                </div>
                <LevelBadge level={platform.accuracy.level} label={`Finds the right cause: ${platform.accuracy.label}`} />
              </div>

              <div className="mt-6" role="img" aria-label={`How often AEGIS finds the right cause: ${platform.accuracy.label}`}>
                <div className="grid grid-cols-4 gap-1.5">
                  {SCALE.map((s) => {
                    const on = s.key === platform.accuracy.level;
                    return (
                      <div key={s.key}>
                        <div className={`h-2 rounded-full ${on ? "bg-[#a3197f]" : "bg-[rgba(17,24,39,0.12)]"}`} />
                        <p className={`mt-2 text-center text-[11px] ${on ? "font-bold" : "text-[rgba(17,24,39,0.68)]"}`}>{s.label}</p>
                      </div>
                    );
                  })}
                </div>
              </div>
              <p className="mt-5 text-sm">{platform.accuracy.detail}</p>
              <details className="mt-3 text-xs text-[rgba(17,24,39,0.68)]">
                <summary className="cursor-pointer font-semibold text-[#111827]">How we decide this</summary>
                <p className="mt-2">{platform.accuracy.rule} {platform.accuracy.targetTop3Percent}% is the goal we set before the tests, not a result. The results come from {platform.accuracy.source}.</p>
              </details>
            </section>

            <section aria-label="Key numbers" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Tile
                label="Answers with proof"
                value={platform.verification.rate === null ? "n/a" : `${Math.round(platform.verification.rate * 100)}%`}
                sub={platform.verification.modelHypotheses ? `In ${platform.verification.fullyVerified} of ${platform.verification.modelHypotheses} answers of the AI, every line named as proof really exists (${platform.verification.scope}). This does not mean the answer is right.` : "The AI has not answered here yet"}
              />
              <Tile
                label="Real tests done"
                value={`${platform.accuracy.scored} of ${platform.accuracy.planned}`}
                sub={`AEGIS had the right cause in its first 3 answers in ${platform.accuracy.top3} of ${platform.accuracy.scored}. A simple search: ${platform.accuracy.baselineTop3} of ${platform.accuracy.scored}.`}
              />
              <Tile
                label="Times the AI was used"
                value={String(platform.runs.modelRuns)}
                sub={`${platform.runs.total} searches in total. In ${platform.runs.failedRuns} the AI did not answer and fixed rules took over. ${platform.runs.retries} second tries.`}
              />
              <Tile label="Work finished" value={`${platform.completion.percent}%`} sub={`Counted on ${platform.completion.asOf}. Only work that is built and tested counts in full.`} />
            </section>

            <section aria-labelledby="areas" className="panel p-6 md:p-8">
              <h2 id="areas" className="font-display text-xl">What works, and how well did we check it?</h2>
              <p className="mt-1 text-sm text-[rgba(17,24,39,0.68)]">Our own judgement, with the reason for each part.</p>
              <ul className="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-[rgba(17,24,39,0.68)]">
                {(Object.keys(platform.levels) as Level[]).map((k) => (
                  <li key={k} className="flex items-center gap-2"><LevelBadge level={k} label={k === "not-established" ? "None" : k[0].toUpperCase() + k.slice(1)} /> {platform.levels[k]}</li>
                ))}
              </ul>
              <div className="mt-5 overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-[rgba(17,24,39,0.15)] text-xs text-[rgba(17,24,39,0.68)]">
                      <th scope="col" className="py-2 pr-4 font-bold">Part</th>
                      <th scope="col" className="py-2 pr-4 font-bold">How well checked</th>
                      <th scope="col" className="py-2 font-bold">Why</th>
                    </tr>
                  </thead>
                  <tbody>
                    {platform.assessments.map((a) => (
                      <tr key={a.area} className="border-b border-[rgba(17,24,39,0.09)] align-top">
                        <th scope="row" className="py-3 pr-4 font-semibold">{a.area}</th>
                        <td className="py-3 pr-4"><LevelBadge level={a.level} label={a.levelLabel} /></td>
                        <td className="py-3 text-[rgba(17,24,39,0.78)]">
                          {a.evidence}{" "}
                          <a href={`${REPO}/blob/main/${a.doc}`} target="_blank" rel="noreferrer" className="whitespace-nowrap underline">{a.doc}</a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section aria-labelledby="results" className="panel p-6 md:p-8">
              <h2 id="results" className="font-display text-xl">We broke a test shop on purpose</h2>
              <p className="mt-1 text-sm text-[rgba(17,24,39,0.68)]">So we know the true cause and can check the answer. The wrong answers are listed too. The test shop is the OpenTelemetry Demo.</p>
              {platform.accuracy.rows.length === 0 && <p className="mt-4 text-sm">{platform.accuracy.detail}</p>}
              <div className={platform.accuracy.rows.length === 0 ? "hidden" : "mt-4 overflow-x-auto"}>
                <table className="w-full min-w-[560px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-[rgba(17,24,39,0.15)] text-xs text-[rgba(17,24,39,0.68)]">
                      <th scope="col" className="py-2 pr-4 font-bold">Test</th>
                      <th scope="col" className="py-2 pr-4 font-bold">What we broke</th>
                      <th scope="col" className="py-2 pr-4 font-bold">First 3 answers of AEGIS</th>
                      <th scope="col" className="py-2 font-bold">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {platform.accuracy.rows.map((r) => (
                      <tr key={r.faultId} className="border-b border-[rgba(17,24,39,0.09)]">
                        <th scope="row" className="py-3 pr-4 font-semibold">{r.faultId}</th>
                        <td className="py-3 pr-4">{r.truth}</td>
                        <td className="py-3 pr-4">{r.aegis.join(", ") || "-"}</td>
                        <td className="py-3"><span className={`badge ${r.aegisRank && r.aegisRank <= 3 ? "badge-good" : "badge-bad"}`}>{r.aegisRank ? `Found, place ${r.aegisRank}` : "Not found"}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-xs text-[rgba(17,24,39,0.68)]">{platform.accuracy.planned - platform.accuracy.scored} of {platform.accuracy.planned} planned tests have no valid result yet. They are not counted on this page (see docs/SCENARIOS.md).</p>
            </section>
          </>
        )}

        {!platform && !notice && (
          <p role="status" className="panel px-4 py-3 text-sm">The numbers could not be loaded. The free server may be waking up: reload in a minute.</p>
        )}

        <p className="pb-6 text-xs text-[rgba(17,24,39,0.68)]">
          AEGIS is a prototype. It does not repair your app by itself and is not ready for real companies yet. The numbers above come from this server&apos;s database;
          the test results come from {platform?.accuracy.source ?? "the repository"}. How finished work is counted: {platform?.completion.rule ?? "see docs/REQUIREMENTS_PROGRESS.md"}
        </p>
      </main>
    </div>
  );
}
