"use client";

import type { AuditEntry, GateState } from "@/lib/decisions";
import { PARTS, utc, type Analysis, type Candidate, type Cause, type Observed, type Problem, type Reason } from "@/lib/workbenchView";
import { Cite } from "./SavedEvidence";

const muted = "text-ui-ink2";
const box = "grid min-w-0 gap-x-6 gap-y-2 border-t border-ui-line py-4 md:grid-cols-[11rem_minmax(0,1fr)] [&>*:not(.side)]:md:col-start-2";

const Fault = ({ o }: { o: Observed }) => <li><b>{o.service}</b> {o.text} <Cite ids={o.evidence} /></li>;

/** Four different things that must never be mixed up: what was measured, what AEGIS suspects, what a person confirmed, and what a person has only seen. */
export function WhatIsKnown({ a, gate, since }: { a: Analysis; gate: GateState; since: AuditEntry[] | null }) {
  const causes = a.problems.flatMap((p) => p.causes);
  const last = since ? [...since].reverse().find((e) => e.action === "confirm" || e.action === "correct" || e.action === "reject") : undefined;
  const seen = (since ?? []).filter((e) => e.action === "acknowledge");
  const decided = gate !== "no-diagnosis" && gate !== "rejected";
  return (
    <div className="mt-4 border-b border-ui-line">
      <section className={box} aria-label="Observed facts">
        <div className="side"><h3 className="text-[13px] font-bold">1 · OBSERVED FACTS</h3><p className={`mt-1 text-[13px] ${muted}`}>Measured in the telemetry.</p></div>
        {a.observed.length ? <ul className="space-y-1.5 text-sm leading-relaxed">{a.observed.slice(0, 4).map((o) => <Fault key={o.service + o.signal} o={o} />)}</ul> : <p className="text-sm">Nothing abnormal was observed.</p>}
        {a.observed.length > 4 && <details className="text-sm"><summary className="cursor-pointer text-[13px] font-semibold">{a.observed.length - 4} more</summary><ul className="mt-2 space-y-1.5">{a.observed.slice(4).map((o) => <Fault key={o.service + o.signal} o={o} />)}</ul></details>}
      </section>
      <section className={box} aria-label="Suspected cause">
        <div className="side"><h3 className="text-[13px] font-bold">2 · SUSPECTED CAUSE</h3><p className={`mt-1 text-[13px] ${muted}`}>A hypothesis of fixed rules. Not confirmed.</p></div>
        {causes.length ? <ul className="space-y-1.5 text-sm leading-relaxed">{causes.map((c) => <li key={c.service + c.failure}><b>{c.title}</b>. Confidence: {c.confidence}. <Cite ids={c.evidence} /></li>)}</ul> : <p className="text-sm leading-relaxed"><b>{a.answer === "no fault found" ? "None: no fault was found." : "None named."}</b> {a.reason}{" "}<Cite ids={a.evidence} /></p>}
      </section>
      <section className={box} aria-label="Conclusion of a person">
        <div className="side"><h3 className="text-[13px] font-bold">3 · CONFIRMED BY A PERSON{decided && <span aria-hidden="true" className="ml-1.5 text-ui-good">✓</span>}</h3></div>
        <p className="break-words text-sm leading-relaxed">{!since ? "This is an earlier investigation. Its own decisions are listed with it." : last ? <>{last.detail}<span className="mt-1 block text-xs opacity-80">{last.actor}, {utc(last.at)}</span></> : "Nobody has confirmed a cause."}</p>
      </section>
      <section className={box} aria-label="Acknowledged faults">
        <div className="side"><h3 className="text-[13px] font-bold">4 · ACKNOWLEDGED FAULTS</h3><p className={`mt-1 text-[13px] ${muted}`}>A person has seen the fault. This confirms no cause.</p></div>
        <p className="text-sm">{!since ? "Shown with the newest investigation." : `${new Set(seen.map((e) => e.detail)).size} of ${a.observed.length} acknowledged.`}</p>
      </section>
    </div>
  );
}

function Reasons({ title, rows, none }: { title: string; rows: Reason[]; none: string }) {
  return (
    <div className="mt-3">
      <h5 className="text-xs font-bold">{title}</h5>
      {rows.length ? <ul className="mt-1 space-y-1.5 text-sm">{rows.map((r, i) => <li key={i} className="break-words">{typeof r.points === "number" && <span className="font-mono-ui mr-1.5 text-xs font-semibold">{r.points > 0 ? "+" : ""}{Math.round(r.points * 10) / 10}</span>}{r.text} <Cite ids={r.evidence} /></li>)}</ul> : <p className={`mt-1 text-sm ${muted}`}>{none}</p>}
    </div>
  );
}

function CandidateCard({ c, cause, best, open }: { c: Candidate; cause?: Cause; best: Candidate; open: boolean }) {
  const behind = Math.round((best.points - c.points) * 10) / 10;
  return (
    <details open={open} className={`border-t py-4 ${cause ? "border-t-2 border-ui-ink" : "border-ui-line"}`}>
      <summary className="cursor-pointer">
        <span className="text-sm font-bold">{c.service}</span>{" "}
        <span className={`badge ml-1 ${cause ? "" : "!border-dashed !bg-transparent"}`}>{cause ? `SUSPECTED CAUSE · CONFIDENCE ${cause.confidence.toUpperCase()}` : "OTHER EXPLANATION"}</span>
        <span className="mt-2 flex items-center gap-3 text-xs">
          <span aria-hidden="true" className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-ui-track"><span className={`block h-full rounded-full ${cause ? "bg-ui-inv" : "bg-ui-ink2"}`} style={{ width: `${Math.max(0, Math.min(100, c.points))}%` }} /></span>
          <span className="shrink-0 font-semibold">{Math.round(c.points)} of 100 evidence points</span>
        </span>
      </summary>
      <p className={`mt-3 text-xs ${muted}`}>{c.note} <Cite ids={c.evidence} label="Calculation of the points" /></p>
      {cause && <p className="mt-2 text-sm"><b>Confidence {cause.confidence}:</b> {cause.confidenceReasons.join("; ")}.</p>}
      {cause?.open && <p role="note" className="mt-2 rounded-xl bg-ui-well px-3 py-2 text-sm"><b>Still open:</b> {cause.open}</p>}
      {!cause && <p className="mt-2 text-sm"><b>Why it is not named:</b> {behind > 0 ? `${behind} points behind ${best.service}.` : "The conditions for naming a cause are not met."}{(c.parts.O ?? 0) === 0 ? " The stored requests do not start to fail or slow down here." : ""}{(c.parts.E ?? 0) < 0 ? " A service that it calls explains its trouble." : ""}</p>}
      <Reasons title="FOR IT" rows={c.supports} none="Nothing in the stored data." />
      <Reasons title="AGAINST IT" rows={c.opposes} none="Nothing in the stored data. This is not a proof." />
      {c.couldNotBeJudged.length > 0 && <Reasons title="Could not be judged" rows={c.couldNotBeJudged.map((r) => ({ ...r, points: undefined }))} none="" />}
      <details className="mt-3 text-xs"><summary className="cursor-pointer font-semibold">Points in detail</summary>
        <table className="mt-2 w-full max-w-md text-left"><tbody>{PARTS.map(([k, label]) => <tr key={k} className="border-t border-ui-line"><th scope="row" className="py-1 font-normal">{label}</th><td className="font-mono-ui text-right">{Math.round((c.parts[k] ?? 0) * 10) / 10}</td></tr>)}</tbody></table>
      </details>
    </details>
  );
}

function OneProblem({ p, focus }: { p: Problem; focus?: string }) {
  const best = p.candidates[0];
  const named = new Map(p.causes.map((c) => [c.service, c]));
  return (
    <section aria-label={`Problem ${p.problem}`}>
      <h4 className="text-sm font-bold">Problem {p.problem}: {p.failedRequests.toLocaleString("en")} failed and {p.slowRequests.toLocaleString("en")} slow requests{!p.connectedByTraces && " (not connected by traces)"}</h4>
      {p.missing.length > 0 && <div role="note" className="mt-2 rounded-2xl border border-dashed border-ui-line2 p-3 text-sm"><b>No cause is named here.</b><ul className="mt-1 list-disc space-y-1 pl-5">{p.missing.map((m) => <li key={m.condition}>{m.text} <span className={muted}>What would help: {m.wouldHelp}.</span> <Cite ids={m.evidence} /></li>)}</ul></div>}
      <div className="mt-3 border-b border-ui-line">{p.candidates.map((c, i) => <CandidateCard key={`${c.service}-${focus}`} c={c} cause={named.get(c.service)} best={best} open={focus ? c.service === focus : i === 0} />)}</div>
      {p.moreCandidates > 0 && <p className={`mt-2 text-xs ${muted}`}>{p.moreCandidates} weaker candidate(s) are not listed.</p>}
    </section>
  );
}

export function RootCauses({ a, focus }: { a: Analysis; focus?: string }) {
  const extra = a.missing.filter((m) => !a.problems.some((p) => p.missing.some((x) => x.text === m.text)));
  return (
    <div className="mt-6 space-y-6">
      <h3 className="font-display text-lg">Possible causes and what speaks for and against them</h3>
      {!a.problems.length && <p className="text-sm">No failed or slow requests could be grouped into a problem, so no service is compared.</p>}
      {extra.length > 0 && <ul className="list-disc space-y-1 pl-5 text-sm">{extra.map((m) => <li key={m.text}><b>Missing: {m.condition}.</b> {m.text} <span className={muted}>What would help: {m.wouldHelp}.</span> <Cite ids={m.evidence} /></li>)}</ul>}
      {a.problems.map((p) => <OneProblem key={p.problem} p={p} focus={p.causes.some((c) => c.service === focus) ? focus : undefined} />)}
      {a.moreProblems > 0 && <p className={`text-xs ${muted}`}>{a.moreProblems} smaller problem(s) are not listed.</p>}
    </div>
  );
}
