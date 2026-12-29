import Link from "next/link";
import { AppFrame } from "./app/AppFrame";
import { DashboardViews } from "./dashboard/DashboardViews";
import { OpsDashboard } from "./dashboard/OpsDashboard";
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

type Company = { org?: Org | null; orgs?: OrgRef[] };

const soft = "text-ui-ink2";
const rule = "border-ui-line";

/** One line of the comparison: every bar starts at zero, and the target is a mark on the same scale. */
function Bar({ name, share, text, strong = false }: { name: string; share: number; text: string; strong?: boolean }) {
  return (
    <>
      <dt className={`text-[15px] ${strong ? "font-bold" : ""}`}>{name}</dt>
      <dd className="flex min-w-0 items-center gap-3">
        <span aria-hidden="true" className="relative h-4 min-w-0 flex-1 bg-ui-hover"><span className={`absolute inset-y-0 left-0 rounded-r-[2px] ${strong ? "bg-ui-brand" : "bg-ui-ink2"}`} style={{ width: `${share}%` }} /></span>
        <span className="figure w-14 shrink-0 text-right text-[15px] font-bold">{text}</span>
      </dd>
    </>
  );
}

type Row = Platform["accuracy"]["rows"][number];

/** What AEGIS answered for every fault that the team caused itself. The right answer is marked where it stands, and a miss stays a miss. */
function Ledger({ rows }: { rows: Row[] }) {
  const places = ["First answer", "Second", "Third"];
  return (
    <table className="w-full text-left text-sm">
      <caption className="sr-only">Every scored fault: the true cause, the first three answers of AEGIS, and the result</caption>
      <thead className={`text-[13px] ${soft} max-md:sr-only`}>
        <tr>{["Fault", "True cause", ...places, "Result"].map((h) => <th key={h} scope="col" className={`whitespace-nowrap border-b ${rule} py-2 pr-3 font-semibold last:pr-0`}>{h}</th>)}</tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.faultId} className={`border-b ${rule} max-md:grid max-md:grid-cols-[3.5rem_minmax(0,1fr)_auto] max-md:gap-x-2 max-md:py-2.5`}>
            <th scope="row" className="py-1.5 pr-3 font-bold max-md:py-0">{r.faultId}</th>
            <td className="py-1.5 pr-3 font-semibold max-md:py-0"><span className="md:hidden">Cause: </span>{r.truth}</td>
            {places.map((place, i) => {
              const name = r.aegis[i], right = name === r.truth;
              return (
                <td key={place} className="py-1.5 pr-3 max-md:col-start-2 max-md:row-start-[var(--row)] max-md:py-0 max-md:text-sm" style={{ "--row": i + 2 } as React.CSSProperties}>
                  <span className="md:hidden">{i + 1}. </span>
                  <span className={right ? "inline-block md:-ml-2 rounded-lg bg-ui-inv px-2 py-0.5 font-bold text-ui-oninv" : soft}>{name ?? "No answer"}{right && <span className="sr-only"> (right)</span>}</span>
                </td>
              );
            })}
            <td className="whitespace-nowrap py-1.5 font-bold max-md:col-start-3 max-md:row-start-1 max-md:py-0">{r.aegisRank ? <span className="text-ui-good">✓ Found</span> : <span className="text-ui-bad">✕ Missed</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const ORDER = ["verified", "tested", "partial", "not-established"];

export function PlatformDashboard({ user, platform, notice, org, orgs }: Company & { user: { name: string; email: string } | null; platform: Platform | null; notice?: string }) {
  const a = platform?.accuracy, share = (n: number) => (a?.scored ? Math.round((n / a.scored) * 100) : 0);
  const groups = platform ? [...ORDER, ...platform.assessments.map((x) => x.level)].filter((l, i, all) => all.indexOf(l) === i)
    .map((level) => ({ level, areas: platform.assessments.filter((x) => x.level === level) })).filter((g) => g.areas.length) : [];
  const open = a ? a.planned - a.scored : 0;
  const trust = (
    <div>
      <p className={`mb-4 max-w-[75ch] text-[15px] leading-relaxed ${soft}`}>We broke a running system on purpose and wrote down every answer. The misses are listed too.</p>
      {platform && a ? (
        <>
            <section aria-labelledby="conf" className={`panel grid ${a.scored ? "xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]" : ""}`}>
              <div className="min-w-0 p-6 md:p-8">
                <h2 id="conf" className="font-display text-xl">Can you trust AEGIS?</h2>
                {a.scored ? (
                  <>
                    <p className="figure font-display mt-5 text-[4.75rem] leading-none tracking-[-0.04em]">{a.top3}<span className="text-[2.25rem] tracking-[-0.02em]"> of {a.scored}</span></p>
                    <p className="mt-3 max-w-[34ch] text-base font-semibold leading-snug">tests: AEGIS had the true cause in its first three answers. The accuracy is {a.label.toLowerCase()}.</p>
                    <dl className="mt-7 grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-3" aria-label="Share of faults with the true cause among the first three answers">
                      <Bar name="AEGIS" share={share(a.top3)} text={`${share(a.top3)}%`} strong />
                      <Bar name="Baseline" share={share(a.baselineTop3)} text={`${share(a.baselineTop3)}%`} />
                      <Bar name="Our target" share={a.targetTop3Percent} text={`${a.targetTop3Percent}%`} />
                    </dl>
                    <p className={`mt-3 text-sm leading-relaxed ${soft}`}>The baseline is the same AI model with the raw log pasted in. We set the target in advance{share(a.top3) < a.targetTop3Percent ? ", and it is not reached" : ""}.</p>
                  </>
                ) : <p className="mt-4 max-w-[60ch] text-base"><b>No measured results yet.</b> {a.detail}</p>}
                <details className="mt-6 text-sm">
                  <summary className="min-h-11 cursor-pointer content-center font-semibold">How we decide this</summary>
                  <div className={`space-y-2 leading-relaxed ${soft}`}>
                    <p>{platform.headline}</p>
                    <p>The levels are: not known yet, low, medium, goal reached. {a.rule} The {a.targetTop3Percent}% figure is the goal we set before the tests, not a result. The results come from {a.source}.</p>
                  </div>
                </details>
              </div>
              {a.rows.length > 0 && (
                <div className={`min-w-0 border-t ${rule} p-6 xl:border-l xl:border-t-0`}>
                  <h3 className="font-display mb-3 text-xl">What we broke, and what AEGIS answered</h3>
                  <Ledger rows={a.rows} />
                  {open > 0 && <p className={`mt-3 text-sm ${soft}`}>{open} of {a.planned} planned tests have no valid result yet and are not counted on this page (see docs/SCENARIOS.md).</p>}
                </div>
              )}
            </section>

            <details className="panel mt-4 p-6 md:p-8"><summary className="w-fit cursor-pointer font-display text-xl">Details: what works, and how well we checked it</summary>
            <div className="mt-8 grid gap-x-14 gap-y-12 xl:grid-cols-[minmax(0,8fr)_minmax(0,4fr)]">
              <section aria-labelledby="areas" className="min-w-0">
                <h2 id="areas" className="font-display text-2xl">What works, and how well did we check it?</h2>
                <p className={`mt-1 max-w-[65ch] text-[15px] leading-relaxed ${soft}`}>Our own judgement, with the reason for each part.</p>
                <div className={`mt-5 border-b ${rule}`}>
                  {groups.map((g) => (
                    <section key={g.level} aria-label={g.areas[0].levelLabel} className={`grid gap-x-8 gap-y-3 border-t ${rule} py-5 md:grid-cols-[11rem_minmax(0,1fr)]`}>
                      <h3 className="text-[15px] font-bold leading-snug">{g.areas[0].level === "low" ? `Measured: ${g.areas[0].levelLabel.toLowerCase()}` : g.areas[0].levelLabel}</h3>
                      <dl className="min-w-0 space-y-4">
                        {g.areas.map((x) => (
                          <div key={x.area}>
                            <dt className="text-[15px] font-bold">{x.area}</dt>
                            <dd className={`mt-0.5 max-w-[72ch] text-[15px] leading-relaxed ${soft}`}>{x.evidence} <a href={`${REPO}/blob/main/${x.doc}`} target="_blank" rel="noreferrer" className="break-words underline underline-offset-2">{x.doc}</a></dd>
                          </div>
                        ))}
                      </dl>
                    </section>
                  ))}
                </div>
              </section>

              <section aria-labelledby="counted" className="min-w-0">
                <h2 id="counted" className="font-display text-2xl">Counted here</h2>
                <p className={`mt-1 text-[15px] leading-relaxed ${soft}`}>From the database of this server.</p>
                <dl className={`mt-5 border-b ${rule}`}>
                  {([
                    ["Searches for a cause", String(platform.runs.total), `${platform.runs.modelRuns} with the AI. In ${platform.runs.failedRuns} the AI did not answer and fixed rules took over. ${platform.runs.retries} second tries`],
                    ["Answers with proof", platform.verification.rate === null ? "None yet" : `${Math.round(platform.verification.rate * 100)}%`, platform.verification.modelHypotheses ? `In ${platform.verification.fullyVerified} of ${platform.verification.modelHypotheses} answers of the AI, every line named as proof really exists (${platform.verification.scope}). This does not mean the answer is right` : "The AI has not answered here yet"],
                    ["Work finished", `${platform.completion.percent}%`, `Counted on ${platform.completion.asOf}. Only work that is built and tested counts in full`],
                  ] as const).map(([name, value, note]) => (
                    <div key={name} className={`grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-5 border-t ${rule} py-4`}>
                      <dt className="text-[15px] font-bold">{name}</dt>
                      <dd className="figure font-display text-xl">{value}</dd>
                      <dd className={`col-span-2 mt-0.5 text-sm leading-relaxed ${soft}`}>{note}</dd>
                    </div>
                  ))}
                </dl>
              </section>
            </div>
            </details>
        </>
      ) : <p role="status" className="panel px-5 py-4">The numbers could not be loaded. The free server may be waking up: reload in a minute.</p>}
      <p className={`mt-6 max-w-[90ch] text-sm leading-relaxed ${soft}`}>AEGIS is a prototype and not ready for real companies yet. <Link href="/workbench/evaluation" className="font-semibold underline underline-offset-4">Run the accuracy test yourself</Link></p>
    </div>
  );
  return (
    <AppFrame active="dashboard" user={user} org={org} orgs={orgs}>
      <div className="mx-auto max-w-[1440px] px-4 pb-12 md:px-7">
        {notice ? <><h1 className="font-display pb-4 pt-6 text-[1.75rem]">Dashboard</h1><p role="status" className="panel px-5 py-4 text-[15px]">{notice}</p><Link href="/workbench" className="btn-primary mt-4">Open the workbench</Link></>
          : <DashboardViews operations={<OpsDashboard key={org?.id ?? "open"} orgId={org?.id ?? null} />} trust={trust} />}
      </div>
    </AppFrame>
  );
}
