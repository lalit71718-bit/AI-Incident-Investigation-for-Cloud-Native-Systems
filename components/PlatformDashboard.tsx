import Link from "next/link";
import { Logo } from "./Logo";
import { LogoutButton } from "./LogoutButton";
import { OrgSwitcher } from "./OrgSwitcher";
import { SetupHint } from "./SetupHint";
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
    verified: "bg-[#e048c4] text-[#050505] border-[#e048c4]",
    tested: "bg-[#050505] text-[#ece8dc] border-[#050505]",
    partial: "bg-[rgba(224,72,196,0.14)] text-[#050505] border-[rgba(224,72,196,0.5)]",
    low: "bg-[rgba(224,72,196,0.14)] text-[#050505] border-[rgba(224,72,196,0.5)]",
    moderate: "bg-[rgba(224,72,196,0.14)] text-[#050505] border-[rgba(224,72,196,0.5)]",
    "meets-target": "bg-[#050505] text-[#ece8dc] border-[#050505]",
    "not-established": "bg-transparent text-[#050505] border-dashed border-[rgba(5,5,5,0.5)]",
  };
  const mark: Record<string, string> = { verified: "✓ ", tested: "● ", partial: "◐ ", "not-established": "○ " };
  return <span className={`inline-flex max-w-full items-center rounded-full border px-3 py-1 text-[11px] font-bold tracking-[0.1em] ${style[level] ?? style.partial}`}>{(mark[level] ?? "◐ ") + label.toUpperCase()}</span>;
}

const SCALE = [
  { key: "not-established", label: "Not known yet" },
  { key: "low", label: "Low" },
  { key: "moderate", label: "Medium" },
  { key: "meets-target", label: "Goal reached" },
];

type Company = { org?: Org | null; orgs?: OrgRef[] };

export function AppHeader({ active, user, org = null, orgs = [] }: { active: "dashboard" | "workbench" | "telemetry" | "monitoring" | "company" | "start"; user: { name: string; email: string } | null } & Company) {
  const link = (on: boolean) => `rounded-full px-3 py-2 text-xs font-bold transition sm:px-4 ${on ? "bg-[#050505] text-[#ece8dc]" : "text-[rgba(5,5,5,0.68)] hover:bg-[rgba(224,72,196,0.14)]"}`;
  return (
    <>
    <header className="border-b border-[rgba(5,5,5,0.09)] bg-[#f7f5ee]">
      <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-3 px-5 py-3.5 md:px-8">
        <div className="flex min-w-0 flex-wrap items-center gap-x-6 gap-y-2">
          <Link href="/" aria-label="AEGIS landing page"><Logo /></Link>
          <nav aria-label="Platform" className="flex flex-wrap gap-1">
            <Link href="/dashboard" className={link(active === "dashboard")} aria-current={active === "dashboard" ? "page" : undefined}>Dashboard</Link>
            <Link href="/workbench" className={link(active === "workbench")} aria-current={active === "workbench" ? "page" : undefined}>Workbench</Link>
            <Link href="/telemetry" className={link(active === "telemetry")} aria-current={active === "telemetry" ? "page" : undefined}>Telemetry</Link>
            {org && <Link href="/monitoring" className={link(active === "monitoring")} aria-current={active === "monitoring" ? "page" : undefined}>Monitoring</Link>}
            {org && <Link href="/company" className={link(active === "company")} aria-current={active === "company" ? "page" : undefined}>Company</Link>}
          </nav>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          <OrgSwitcher org={org} orgs={orgs} />
          {user && <span className="hidden text-xs text-[rgba(5,5,5,0.68)] lg:inline" title={user.email}>Signed in as <strong>{user.name}</strong></span>}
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
      <p className="font-mono-ui text-[11px] font-bold tracking-[0.14em] text-[rgba(5,5,5,0.68)]">{label}</p>
      <p className="font-display mt-2 text-3xl">{value}</p>
      <p className="mt-1 text-xs text-[rgba(5,5,5,0.68)]">{sub}</p>
    </div>
  );
}

export function PlatformDashboard({ user, platform, notice, org, orgs }: Company & { user: { name: string; email: string } | null; platform: Platform | null; notice?: string }) {
  const first = user?.name?.split(" ")[0];
  return (
    <div className="surface-cream min-h-screen text-[#050505]">
      <AppHeader active="dashboard" user={user} org={org} orgs={orgs} />
      <main className="mx-auto max-w-[1200px] space-y-6 px-5 py-8 md:px-8">
        <section className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <span className="badge badge-ink">DASHBOARD</span>
            <h1 className="font-display mt-3 text-3xl md:text-4xl">{first ? `Welcome, ${first}.` : "Welcome."}</h1>
            <p className="mt-2 max-w-2xl text-sm text-[rgba(5,5,5,0.68)]">
              How far can you trust AEGIS today? This page answers honestly, with test results. To find the cause of a problem, open the workbench.
            </p>
          </div>
          <Link href="/workbench" className="btn-primary text-sm">Open the workbench →</Link>
        </section>

        {notice && <p role="status" className="panel px-4 py-3 text-sm">{notice}</p>}

        {platform && (
          <>
            <section aria-labelledby="conf" className="panel p-6 md:p-8">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="max-w-2xl">
                  <h2 id="conf" className="font-display text-2xl">Can you trust AEGIS?</h2>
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
                        <div className={`h-3 rounded-full ${on ? "bg-[#e048c4] shadow-[0_0_0_4px_rgba(224,72,196,0.14)]" : "bg-[rgba(5,5,5,0.12)]"}`} />
                        <p className={`mt-2 text-center text-[11px] ${on ? "font-bold" : "text-[rgba(5,5,5,0.55)]"}`}>{s.label}</p>
                      </div>
                    );
                  })}
                </div>
              </div>
              <p className="mt-5 text-sm">{platform.accuracy.detail}</p>
              <details className="mt-3 text-xs text-[rgba(5,5,5,0.68)]">
                <summary className="cursor-pointer font-semibold text-[#050505]">How we decide this</summary>
                <p className="mt-2">{platform.accuracy.rule} {platform.accuracy.targetTop3Percent}% is the goal we set before the tests, not a result. The results come from {platform.accuracy.source}.</p>
              </details>
            </section>

            <section aria-label="Key numbers" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Tile
                label="ANSWERS WITH PROOF"
                value={platform.verification.rate === null ? "n/a" : `${Math.round(platform.verification.rate * 100)}%`}
                sub={platform.verification.modelHypotheses ? `In ${platform.verification.fullyVerified} of ${platform.verification.modelHypotheses} answers of the AI, every line named as proof really exists (${platform.verification.scope}). This does not mean the answer is right.` : "The AI has not answered here yet"}
              />
              <Tile
                label="REAL TESTS DONE"
                value={`${platform.accuracy.scored} of ${platform.accuracy.planned}`}
                sub={`AEGIS had the right cause in its first 3 answers in ${platform.accuracy.top3} of ${platform.accuracy.scored}. A simple search: ${platform.accuracy.baselineTop3} of ${platform.accuracy.scored}.`}
              />
              <Tile
                label="TIMES THE AI WAS USED"
                value={String(platform.runs.modelRuns)}
                sub={`${platform.runs.total} searches in total. In ${platform.runs.failedRuns} the AI did not answer and fixed rules took over. ${platform.runs.retries} second tries.`}
              />
              <Tile label="WORK FINISHED" value={`${platform.completion.percent}%`} sub={`Counted on ${platform.completion.asOf}. Only work that is built and tested counts in full.`} />
            </section>

            <section aria-labelledby="areas" className="panel p-6 md:p-8">
              <h2 id="areas" className="font-display text-2xl">What works, and how well did we check it?</h2>
              <p className="mt-1 text-sm text-[rgba(5,5,5,0.68)]">Our own judgement, with the reason for each part.</p>
              <ul className="mt-4 flex flex-wrap gap-x-5 gap-y-1 text-xs text-[rgba(5,5,5,0.68)]">
                {(Object.keys(platform.levels) as Level[]).map((k) => (
                  <li key={k} className="flex items-center gap-2"><LevelBadge level={k} label={k === "not-established" ? "None" : k} /> {platform.levels[k]}</li>
                ))}
              </ul>
              <div className="mt-5 overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-[rgba(5,5,5,0.15)] text-[11px] tracking-[0.12em] text-[rgba(5,5,5,0.68)]">
                      <th scope="col" className="py-2 pr-4 font-bold">PART</th>
                      <th scope="col" className="py-2 pr-4 font-bold">HOW WELL CHECKED</th>
                      <th scope="col" className="py-2 font-bold">WHY</th>
                    </tr>
                  </thead>
                  <tbody>
                    {platform.assessments.map((a) => (
                      <tr key={a.area} className="border-b border-[rgba(5,5,5,0.09)] align-top">
                        <th scope="row" className="py-3 pr-4 font-semibold">{a.area}</th>
                        <td className="py-3 pr-4"><LevelBadge level={a.level} label={a.levelLabel} /></td>
                        <td className="py-3 text-[rgba(5,5,5,0.78)]">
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
              <h2 id="results" className="font-display text-2xl">We broke a test shop on purpose</h2>
              <p className="mt-1 text-sm text-[rgba(5,5,5,0.68)]">So we know the true cause and can check the answer. The wrong answers are listed too. The test shop is the OpenTelemetry Demo.</p>
              {platform.accuracy.rows.length === 0 && <p className="mt-4 text-sm">{platform.accuracy.detail}</p>}
              <div className={platform.accuracy.rows.length === 0 ? "hidden" : "mt-4 overflow-x-auto"}>
                <table className="w-full min-w-[560px] text-left text-sm">
                  <thead>
                    <tr className="border-b border-[rgba(5,5,5,0.15)] text-[11px] tracking-[0.12em] text-[rgba(5,5,5,0.68)]">
                      <th scope="col" className="py-2 pr-4 font-bold">TEST</th>
                      <th scope="col" className="py-2 pr-4 font-bold">WHAT WE BROKE</th>
                      <th scope="col" className="py-2 pr-4 font-bold">FIRST 3 ANSWERS OF AEGIS</th>
                      <th scope="col" className="py-2 font-bold">RESULT</th>
                    </tr>
                  </thead>
                  <tbody>
                    {platform.accuracy.rows.map((r) => (
                      <tr key={r.faultId} className="border-b border-[rgba(5,5,5,0.09)]">
                        <th scope="row" className="py-3 pr-4 font-semibold">{r.faultId}</th>
                        <td className="py-3 pr-4">{r.truth}</td>
                        <td className="py-3 pr-4">{r.aegis.join(", ") || "-"}</td>
                        <td className="py-3"><span className={`badge ${r.aegisRank && r.aegisRank <= 3 ? "" : "badge-ink"}`}>{r.aegisRank ? `FOUND · PLACE ${r.aegisRank}` : "NOT FOUND"}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-xs text-[rgba(5,5,5,0.68)]">{platform.accuracy.planned - platform.accuracy.scored} of {platform.accuracy.planned} planned tests have no valid result yet. They are not counted on this page (see docs/SCENARIOS.md).</p>
            </section>
          </>
        )}

        {!platform && !notice && (
          <p role="status" className="panel px-4 py-3 text-sm">The numbers could not be loaded. The free server may be waking up: reload in a minute.</p>
        )}

        <p className="pb-6 text-xs text-[rgba(5,5,5,0.68)]">
          AEGIS is a prototype. It does not repair your app by itself and is not ready for real companies yet. The numbers above come from this server&apos;s database;
          the test results come from {platform?.accuracy.source ?? "the repository"}. How finished work is counted: {platform?.completion.rule ?? "see docs/REQUIREMENTS_PROGRESS.md"}
        </p>
      </main>
    </div>
  );
}
