"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { makeApi } from "@/lib/api";
import { kindOf, utc } from "@/lib/workbenchView";
import { KIND, proofsOf, RULES, SURE } from "./agentWords";
import { Cite } from "./SavedEvidence";
import { Card, Empty, Pill } from "./workbench/ui";

type Report = {
  summary: string; affected: string[]; missing: string[]; removed: number; namesChange: boolean; numbers?: string[]; agreement: string; tools?: string[];
  causes: { service: string; kind: string; confidence: string; why: string; supported: boolean; evidence: { id: string; text: string }[] }[];
  steps: { what: string; why: string; needsApproval: boolean }[];
};
type State = { whyNot: string | null; last: { id: string; state: "running" | "done" | "failed"; problem: string | null; at: string; model: string; requests: number; investigationId: string; report: Report | null } | null };

const Icon = ({ d }: { d: string }) => <svg aria-hidden="true" viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>;
const HOW = [["It reads", "The AI goes through the records that AEGIS saved about this incident.", "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"], ["It explains", "It says where the problem most likely started, and shows the proof.", "M10.500 17a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13zM15.500 15.500 20 20"], ["You decide", "It suggests what to do next. It can change nothing by itself.", "M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM8.500 12.200l2.400 2.400 4.600-5"]];

/** How it works, in three pictures: for everybody who sees this page for the first time. */
function HowItWorks({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="panel px-6 py-10 md:px-10 md:py-12">
      <h2 className="font-display text-center text-[1.75rem] leading-tight">{title}</h2>
      <ol className="mx-auto mt-8 grid max-w-[56rem] gap-8 md:grid-cols-3">{HOW.map(([name, text, d]) => <li key={name} className="flex gap-4 md:block md:text-center"><span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-ui-well md:mx-auto"><Icon d={d} /></span><span className="block md:mt-3"><b className="block text-[17px]">{name}</b><span className="mt-1 block text-[15px] leading-relaxed text-ui-ink2">{text}</span></span></li>)}</ol>
      <div className="mt-9 text-center text-[15px] leading-relaxed">{children}</div>
    </div>
  );
}

function Sure({ level }: { level: string }) {
  const [bars, word, text] = SURE[level] ?? SURE.low;
  return <><p className="mt-2 flex items-center gap-3 text-[1.375rem] font-semibold leading-tight">{word}<span aria-hidden="true" className="flex items-end gap-1">{[1, 2, 3].map((n) => <span key={n} style={{ height: 6 + n * 5 }} className={`w-2 rounded-sm ${n <= bars ? "bg-ui-brand" : "bg-ui-track"}`} />)}</span></p><p className="mt-1.5 text-[15px] leading-relaxed text-ui-ink2">{text}</p></>;
}

function Proofs({ lines }: { lines: string[] }) {
  return <ul className="grid gap-4 [grid-template-columns:repeat(auto-fit,minmax(min(100%,17rem),1fr))]">{proofsOf(lines).slice(0, 3).map((p) => (
    <li key={p.title} className="flex min-w-0 flex-col rounded-xl bg-ui-well p-5">
      <p className="break-words text-[17px] font-semibold leading-snug">{p.title}</p>
      {p.text && <p className="mt-1.5 break-words text-[15px] leading-relaxed text-ui-ink2">{p.text}</p>}
      {p.share !== undefined && <span aria-hidden="true" className="mt-auto block pt-5"><span className="font-display block text-[2rem] leading-none text-ui-bad">{Math.round(p.share * 100)}%</span><span className="mt-2.5 block h-2.5 overflow-hidden rounded-full bg-ui-track"><span className="block h-full rounded-full bg-[var(--color-error)]" style={{ width: `${Math.min(100, p.share * 100)}%` }} /></span></span>}
    </li>
  ))}</ul>;
}

// The agent numbers GitHub changes with G and its own list of signs with A. In the saved evidence G is something else, so only the other ids open an item.
/** The second opinion of an AI model next to the fixed rules. It is read only: decisions stay in the approval gate. */
export function AiAgent({ api, id, newest, canAsk }: { api: ReturnType<typeof makeApi>; id: string; newest: string; canAsk: boolean }) {
  const [state, setState] = useState<State | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const url = `/api/incidents/${encodeURIComponent(id)}/agent`;
  const load = useCallback(() => api.get(url).then(setState, () => {}), [api, url]);
  useEffect(() => { load(); }, [load, newest]);
  const running = state?.last?.state === "running";
  useEffect(() => {
    if (!running) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [running, load]);

  async function ask() {
    setBusy(true); setError("");
    try { await api.send("POST", url); await load(); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  const last = state?.last, r = last?.report;
  const button = state && !state.whyNot && canAsk && !running && <button type="button" disabled={busy || !newest} onClick={ask} className={`${r ? "btn-secondary" : "btn-primary"} text-sm`}>{last ? "Ask again" : "Ask the AI agent"}</button>;
  const first = r?.causes[0], others = r ? r.affected.filter((x) => !r.causes.some((c) => c.service === x)) : [], [good, rulesTitle, rulesText] = RULES[r?.agreement ?? ""] ?? RULES["both open"];
  return (
    <section id="ai-agent" aria-label="AI agent" className="grid gap-5 [&>*]:min-w-0">
      {error && <p role="alert" className="rounded-xl border border-ui-bad bg-ui-panel px-4 py-3 text-[15px] font-semibold">{error}</p>}
      <div aria-live="polite" className="grid gap-5 empty:hidden">
        {!state && <Empty title="Loading…" />}
        {state?.whyNot && !r && <HowItWorks title="The AI helper is switched off here"><p>{state.whyNot}</p><p className="mt-1 text-ui-ink2">AEGIS still finds the cause without it, on the Investigation page.</p></HowItWorks>}
        {state && !state.whyNot && !last && <HowItWorks title={newest ? "Let the AI explain this incident" : "First run an investigation"}>{newest ? button || <p>Your role can read answers, but not ask for one.</p> : <><p>The AI reads what the investigation saved.</p><Link href={`/workbench/investigation?incident=${encodeURIComponent(id)}`} className="btn-primary mt-4 text-sm">Go to the investigation</Link></>}</HowItWorks>}
        {running && <HowItWorks title="The AI is reading the records…"><p className="inline-flex items-center gap-3"><span aria-hidden="true" className="h-2.5 w-2.5 animate-pulse rounded-full bg-ui-brand" />This takes up to two minutes. You can go on working.</p></HowItWorks>}
        {last?.state === "failed" && <Card title="The AI gave no answer this time" action={button}><p className="text-[15px] leading-relaxed">{last.problem}</p><p className="mt-1 text-[15px] text-ui-ink2">The result of the investigation is not affected.</p></Card>}
      </div>
      {r && last && (
        <>
          <section aria-label="The answer" className="rounded-xl bg-ui-inv px-6 py-8 text-ui-oninv md:px-10 md:py-10">
            <p className="text-[17px] text-ui-oninv2">{first ? "The problem most likely starts in" : "What the AI found"}</p>
            <h2 className="font-display mt-1.5 break-words text-[2.25rem] leading-[1.08] md:text-[3.25rem]">{first ? r.causes.map((c) => c.service).join(" and ") : "No clear cause yet"}</h2>
            {first ? r.causes.map((c) => <p key={c.service} className="mt-3 max-w-[60ch] text-[19px] leading-relaxed">{r.causes.length > 1 && <b>{c.service}: </b>}{KIND[c.kind] ?? KIND.other}</p>) : <p className="mt-3 text-[19px] leading-relaxed">The records do not show where it started.</p>}
            {first && others.length > 0 && (
              <div className="mt-8 flex flex-col gap-3 text-ui-ink sm:flex-row sm:items-center">
                <div className="rounded-xl bg-ui-brand px-5 py-3.5 text-[#17131a]"><span className="block text-[13px] font-medium">Starts here</span><b className="break-words text-[17px]">{r.causes.map((c) => c.service).join(", ")}</b></div>
                <span className="flex items-center gap-2 px-1 text-sm text-ui-oninv2"><svg aria-hidden="true" viewBox="0 0 44 16" width="44" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className="max-sm:rotate-90"><path d="M2 8h38M34 2l6 6-6 6" /></svg></span>
                <ul aria-label="Also affected" className="flex flex-wrap gap-3">{others.map((s) => <li key={s} className="rounded-xl bg-ui-panel px-5 py-3.5"><span className="block text-[13px] text-ui-ink2">Also has trouble</span><b className="break-words text-[17px]">{s}</b></li>)}</ul>
              </div>
            )}
          </section>

          <div className="grid gap-5 md:grid-cols-2">
            {first && <Card aria-label="How sure"><h3 className="text-[15px] text-ui-ink2">How sure is the AI?</h3><Sure level={first.confidence} />{!first.supported && <p className="mt-2 text-[15px] font-semibold">No saved record proves this, so treat it as a guess.</p>}</Card>}
            <Card aria-label="Second check"><h3 className="text-[15px] text-ui-ink2">Does a second check agree?</h3><p className={`mt-2 text-[1.375rem] font-semibold leading-tight ${good ? "text-ui-good" : "text-ui-warn"}`}>{good ? "✓ " : "! "}{rulesTitle}</p><p className="mt-1.5 text-[15px] leading-relaxed text-ui-ink2">{rulesText}</p></Card>
          </div>

          <Card title="What to do next" note="Suggestions of the AI. Nothing starts by itself." action={<Link href={`/workbench/approval?incident=${encodeURIComponent(id)}`} className="btn-primary text-sm">Decide about the cause</Link>}>
            {!r.steps.length && <p className="text-[15px]">No steps were suggested.</p>}
            <ol>{r.steps.map((s, i) => (
              <li key={s.what} className="grid grid-cols-[2.25rem_minmax(0,1fr)] gap-x-4 border-t border-ui-line py-5 first:border-0 first:pt-1 last:pb-0">
                <span aria-hidden="true" className="figure grid h-9 w-9 place-items-center rounded-full bg-ui-inv text-[15px] font-semibold text-ui-oninv">{i + 1}</span>
                <div className="min-w-0"><p className="text-[17px] font-semibold leading-snug">{s.what}</p><p className="mt-1 max-w-[75ch] text-[15px] leading-relaxed text-ui-ink2">{s.why}</p>{s.needsApproval && <p className="mt-2.5"><Pill tone="warn">Needs approval by a person first</Pill></p>}</div>
              </li>
            ))}</ol>
          </Card>

          {r.causes.map((c) => c.evidence.length > 0 && (
            <Card key={c.service} title={r.causes.length > 1 ? `The proof for ${c.service}` : "The proof"} note="Counted by AEGIS from the saved records, not written by the AI.">
              <Proofs lines={c.evidence.map((e) => e.text)} />
              <details className="mt-5 text-[15px]"><summary className="w-fit cursor-pointer font-semibold">Show the exact records ({c.evidence.length})</summary><ul className="mt-3 space-y-2">{c.evidence.map((e) => <li key={e.id} className="break-words">{e.text} {kindOf(e.id) !== "Evidence" && e.id[0] !== "G" ? <Cite ids={[e.id]} run={{ incidentId: id, runId: last.investigationId }} /> : <span className="font-mono-ui text-[13px] text-ui-ink2">{e.id}</span>}</li>)}</ul></details>
            </Card>
          ))}

          {(r.namesChange || !!r.numbers?.length) && <div className="grid gap-3 rounded-xl bg-[var(--color-warning-muted)] px-6 py-5 text-[15px] leading-relaxed text-[var(--color-on-warning-muted)]">
            {r.namesChange && <p><b>The code change is a hint, not a proof.</b> A person has to check it.</p>}
            {!!r.numbers?.length && <p className="break-words"><b>Check these numbers.</b> The AI wrote them, but AEGIS did not find them in the records: {r.numbers.join(", ")}.</p>}
          </div>}

          <Card title="In the words of the AI" note="Written by a computer. It can be wrong." action={button}>
            <p className="max-w-[72ch] text-[17px] leading-relaxed">{r.summary}</p>
            {r.causes.map((c) => <p key={c.service} className="mt-3 max-w-[72ch] text-[15px] leading-relaxed text-ui-ink2">{c.why}</p>)}
            {r.missing.length > 0 && <div className="mt-5"><h3 className="text-[15px] font-semibold">What it would still like to know</h3><ul className="mt-1.5 list-disc space-y-1 pl-5 text-[15px] leading-relaxed text-ui-ink2">{r.missing.map((m) => <li key={m}>{m}</li>)}</ul></div>}
            <details className="mt-5 border-t border-ui-line pt-4 text-sm leading-relaxed text-ui-ink2"><summary className="w-fit cursor-pointer font-semibold text-ui-ink">About this answer</summary>
              <p className="mt-2">{`Written by ${last.model} on ${utc(last.at)} from the saved evidence${last.investigationId !== newest ? " of an earlier investigation" : ""}.`} The AI can only read. It cannot change anything.{r.removed > 0 && ` ${r.removed} reference(s) that do not exist were removed.`}</p></details>
          </Card>
        </>
      )}
      {state && !state.whyNot && <p className="text-sm leading-relaxed text-ui-ink2">The records go to Google Gemini on a free plan, where Google may use them to improve its products. Only made-up test data is sent, without names of people.</p>}
    </section>
  );
}
