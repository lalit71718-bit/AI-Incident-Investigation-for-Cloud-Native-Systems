"use client";

import type { AuditEntry, GateState } from "@/lib/decisions";
import { PARTS, utc, type Analysis, type Candidate, type Cause, type Problem, type Reason } from "@/lib/workbenchView";
import { Cite } from "./SavedEvidence";
import { Card, Pill, Table } from "./workbench/ui";

const muted = "text-ui-ink2";
const SIGNAL: Record<string, string> = { errors: "Failed requests", logs: "Error lines", latency: "Slow answers", cpu: "CPU", memory: "Memory", restarts: "Restarts" };

/** What was measured. No judgement about a cause. */
export function ObservedFacts({ a }: { a: Analysis }) {
  return (
    <Card title="What was measured" note="Observed facts from the telemetry. They say what was unusual, not why." aria-label="Observed facts" flush>
      {a.observed.length ? (
        <Table label="Observed facts" head={["Service", "Sign", "What was measured", "Evidence"]} min="44rem">
          {a.observed.map((o) => <tr key={o.service + o.signal}><th scope="row" className="whitespace-nowrap">{o.service}</th><td className="whitespace-nowrap">{SIGNAL[o.signal] ?? o.signal}</td><td>{o.text}</td><td><div className="min-w-24"><Cite ids={o.evidence} /></div></td></tr>)}
        </Table>
      ) : <p className="px-5 py-5 text-[15px] md:px-6">Nothing abnormal was observed.</p>}
    </Card>
  );
}

/** Three things that must never be mixed up: what AEGIS suspects, what a person confirmed, and what a person has only seen. */
export function WhoSaysWhat({ a, gate, since }: { a: Analysis; gate: GateState; since: AuditEntry[] | null }) {
  const causes = a.problems.flatMap((p) => p.causes);
  const last = since ? [...since].reverse().find((e) => e.action === "confirm" || e.action === "correct" || e.action === "reject") : undefined;
  const seen = (since ?? []).filter((e) => e.action === "acknowledge");
  const decided = gate !== "no-diagnosis" && gate !== "rejected";
  const box = "panel min-w-0 p-5 md:p-6", head = "text-[17px] font-semibold leading-snug", soft = `mt-1 text-sm ${muted}`, body = "mt-3 break-words text-[15px] leading-relaxed";
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <section className={box} aria-label="Suspected cause">
        <h2 className={head}>Suspected by AEGIS</h2><p className={soft}>A hypothesis of fixed rules. Not confirmed.</p>
        {causes.length ? <ul className={`${body} space-y-1.5`}>{causes.map((c) => <li key={c.service + c.failure}><b>{c.title}</b>. Confidence: {c.confidence}. <Cite ids={c.evidence} /></li>)}</ul> : <p className={body}><b>{a.answer === "no fault found" ? "None: no fault was found." : "None named."}</b> {a.reason}{" "}<Cite ids={a.evidence} /></p>}
      </section>
      <section className={box} aria-label="Conclusion of a person">
        <h2 className={head}>Confirmed by a person</h2><p className={soft}>Only this unlocks a repair.</p>
        <p className={body}>{!since ? "This is an earlier investigation. Its own decisions are listed with it." : last ? <>{decided && <b aria-hidden="true" className="mr-1.5 text-ui-good">✓</b>}{last.detail}<span className={`mt-1.5 block text-sm ${muted}`}>{last.actor}, {utc(last.at)}</span></> : "Nobody has confirmed a cause."}</p>
      </section>
      <section className={box} aria-label="Acknowledged faults">
        <h2 className={head}>Seen by a person</h2><p className={soft}>Somebody has seen the fault. This confirms no cause.</p>
        <p className={body}>{!since ? "Shown with the newest investigation." : `${new Set(seen.map((e) => e.detail)).size} of ${a.observed.length} acknowledged.`}</p>
      </section>
    </div>
  );
}

function Reasons({ title, rows, none, good }: { title: string; rows: Reason[]; none: string; good?: boolean }) {
  return (
    <div className="min-w-0">
      <h4 className="text-[15px] font-semibold">{title}</h4>
      {rows.length ? <ul className="mt-2 space-y-2.5 text-[15px] leading-relaxed">{rows.map((r, i) => <li key={i} className="grid grid-cols-[2.75rem_minmax(0,1fr)] gap-2 break-words">{typeof r.points === "number" ? <span className={`figure text-right font-semibold ${good ? "text-ui-good" : "text-ui-bad"}`}>{r.points > 0 ? "+" : r.points < 0 ? "−" : ""}{Math.abs(Math.round(r.points * 10) / 10)}</span> : <span aria-hidden="true" className="text-right">–</span>}<span className="min-w-0">{r.text} <Cite ids={r.evidence} /></span></li>)}</ul> : <p className={`mt-2 text-[15px] ${muted}`}>{none}</p>}
    </div>
  );
}

function CandidateRow({ c, rank, cause, best, open }: { c: Candidate; rank: number; cause?: Cause; best: Candidate; open: boolean }) {
  const behind = Math.round((best.points - c.points) * 10) / 10;
  return (
    <details open={open} className="group border-t border-ui-line first:border-0">
      <summary className="grid cursor-pointer list-none items-center gap-x-5 gap-y-2 px-5 py-4 hover:bg-ui-hover md:grid-cols-[minmax(0,15rem)_auto_minmax(6rem,1fr)_auto] md:px-6 [&::-webkit-details-marker]:hidden">
        <span className="text-[17px] font-semibold"><span className={`figure mr-2 font-normal ${muted}`}>{rank}.</span>{c.service}</span>
        <span>{cause ? <Pill tone="bad">{`Suspected cause, confidence ${cause.confidence}`}</Pill> : <Pill>Other explanation</Pill>}</span>
        <span aria-hidden="true" className="h-2 min-w-0 overflow-hidden rounded-full bg-ui-track"><span className={`block h-full rounded-full ${cause ? "bg-ui-brand" : "bg-ui-ink2"}`} style={{ width: `${Math.max(0, Math.min(100, c.points))}%` }} /></span>
        <span className="flex items-center gap-3 text-[15px]"><span><b className="figure">{Math.round(c.points)}</b> of 100 evidence points</span><svg aria-hidden="true" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" className="transition-transform group-open:rotate-180"><path d="M5.5 8l4.500 4.500L14.500 8" /></svg></span>
      </summary>
      <div className="space-y-5 px-5 pb-6 pt-1 md:px-6">
        {cause && <p className="max-w-[80ch] text-[15px] leading-relaxed"><b>Confidence {cause.confidence}:</b> {cause.confidenceReasons.join("; ")}.</p>}
        {cause?.open && <p role="note" className="rounded-lg bg-ui-well px-4 py-3 text-[15px] leading-relaxed"><b>Still open:</b> {cause.open}</p>}
        {!cause && <p className="max-w-[80ch] text-[15px] leading-relaxed"><b>Why it is not named:</b> {behind > 0 ? `${behind} points behind ${best.service}.` : "The conditions for naming a cause are not met."}{(c.parts.O ?? 0) === 0 ? " The stored requests do not start to fail or slow down here." : ""}{(c.parts.E ?? 0) < 0 ? " A service that it calls explains its trouble." : ""}</p>}
        <div className="grid gap-x-10 gap-y-6 lg:grid-cols-2">
          <Reasons title="What speaks for it" rows={c.supports} none="Nothing in the stored data." good />
          <Reasons title="What speaks against it" rows={c.opposes} none="Nothing in the stored data. This is not a proof." />
        </div>
        {c.couldNotBeJudged.length > 0 && <Reasons title="Could not be judged" rows={c.couldNotBeJudged.map((r) => ({ ...r, points: undefined }))} none="" />}
        <details className="text-sm"><summary className="w-fit cursor-pointer font-semibold">How the points are counted</summary>
          <p className={`mt-2 ${muted}`}>{c.note} <Cite ids={c.evidence} label="Calculation of the points" /></p>
          <table className="mt-2 w-full max-w-md text-left"><tbody>{PARTS.map(([k, label]) => <tr key={k} className="border-t border-ui-line"><th scope="row" className="py-1.5 font-normal">{label}</th><td className="figure text-right">{Math.round((c.parts[k] ?? 0) * 10) / 10}</td></tr>)}</tbody></table>
        </details>
      </div>
    </details>
  );
}

function OneProblem({ p, focus, many }: { p: Problem; focus?: string; many: boolean }) {
  const best = p.candidates[0];
  const named = new Map(p.causes.map((c) => [c.service, c]));
  return (
    <section aria-label={`Problem ${p.problem}`} className={many ? "border-t border-ui-line first:border-0" : ""}>
      <h3 className={`px-5 pt-4 text-[15px] md:px-6 ${muted}`}>{many && <b className="text-ui-ink">Problem {p.problem}: </b>}{p.failedRequests.toLocaleString("en")} failed and {p.slowRequests.toLocaleString("en")} slow requests{!p.connectedByTraces && " (not connected by traces)"}</h3>
      {p.missing.length > 0 && <div role="note" className="mx-5 mt-3 rounded-lg border border-dashed border-ui-line2 px-4 py-3 text-[15px] leading-relaxed md:mx-6"><b>No cause is named here.</b><ul className="mt-1.5 list-disc space-y-1.5 pl-5">{p.missing.map((m) => <li key={m.condition}>{m.text} <span className={muted}>What would help: {m.wouldHelp}.</span> <Cite ids={m.evidence} /></li>)}</ul></div>}
      <div className="mt-3 border-t border-ui-line">{p.candidates.map((c, i) => <CandidateRow key={`${c.service}-${focus}`} rank={i + 1} c={c} cause={named.get(c.service)} best={best} open={focus ? c.service === focus : i === 0} />)}</div>
      {p.moreCandidates > 0 && <p className={`px-5 pb-4 text-sm md:px-6 ${muted}`}>{p.moreCandidates} weaker candidate(s) are not listed.</p>}
    </section>
  );
}

export function RootCauses({ a, focus }: { a: Analysis; focus?: string }) {
  const extra = a.missing.filter((m) => !a.problems.some((p) => p.missing.some((x) => x.text === m.text)));
  return (
    <Card title="Possible causes, compared" note="Fixed rules give points for what the evidence shows. The points say how well the evidence fits. They are not the chance of being right." flush>
      {!a.problems.length && <p className="px-5 py-5 text-[15px] md:px-6">No failed or slow requests could be grouped into a problem, so no service is compared.</p>}
      {extra.length > 0 && <ul className="list-disc space-y-1.5 py-4 pl-10 pr-5 text-[15px] leading-relaxed">{extra.map((m) => <li key={m.text}><b>Missing: {m.condition}.</b> {m.text} <span className={muted}>What would help: {m.wouldHelp}.</span> <Cite ids={m.evidence} /></li>)}</ul>}
      {a.problems.map((p) => <OneProblem key={p.problem} p={p} many={a.problems.length > 1} focus={p.causes.some((c) => c.service === focus) ? focus : undefined} />)}
      {a.moreProblems > 0 && <p className={`px-5 pb-4 text-sm md:px-6 ${muted}`}>{a.moreProblems} smaller problem(s) are not listed.</p>}
    </Card>
  );
}
