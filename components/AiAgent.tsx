"use client";

import { useCallback, useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import { kindOf, utc } from "@/lib/workbenchView";
import { Cite } from "./SavedEvidence";
import { Card, Empty, Pill } from "./workbench/ui";

type Report = {
  summary: string; affected: string[]; missing: string[]; removed: number; namesChange: boolean; numbers?: string[]; agreement: string; tools?: string[];
  causes: { service: string; kind: string; confidence: string; why: string; supported: boolean; evidence: { id: string; text: string }[] }[];
  steps: { what: string; why: string; needsApproval: boolean }[];
};
type State = { whyNot: string | null; last: { id: string; state: "running" | "done" | "failed"; problem: string | null; at: string; model: string; requests: number; investigationId: string; report: Report | null } | null };

const AGREES: Record<string, string> = {
  same: "✓ The fixed rules name the same cause.", partly: "The fixed rules agree in part.", different: "! The fixed rules name another cause. Check both.",
  "only the agent": "The fixed rules name no cause.", "only the rules": "! It names no cause, but the fixed rules do. Look at the investigation.", "both open": "The fixed rules name no cause either.",
};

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
  const privacy = state && !state.whyNot && <p className="text-sm leading-relaxed text-ui-ink2">The evidence goes to Google Gemini on a free tier, where Google may use it to improve its products. Only synthetic test data is sent, without names of people.</p>;
  return (
    <section id="ai-agent" aria-label="AI agent" className="grid gap-4 [&>*]:min-w-0">
      {error && <p role="alert" className="rounded-xl border border-ui-bad bg-ui-panel px-4 py-3 text-[15px] font-semibold">{error}</p>}
      <div aria-live="polite" className="grid gap-4 empty:hidden">
        {!state && <Empty title="Loading…" />}
        {state?.whyNot && !r && <Empty title="The AI agent is not available here">{state.whyNot} The fixed rules work without it.</Empty>}
        {state && !state.whyNot && !last && <Empty title="No second opinion yet" action={button}>{newest ? "It reads the saved evidence of the investigation, names a likely cause and writes the next steps." : "Run an investigation first. The AI agent reads its saved evidence."}</Empty>}
        {running && <Card title="The AI agent is reading"><p className="flex gap-3 text-[15px] leading-relaxed"><span aria-hidden="true" className="mt-1.5 h-2.5 w-2.5 shrink-0 animate-pulse rounded-full bg-ui-brand" />It reads the metrics, traces, logs and code changes. This takes up to two minutes.</p></Card>}
        {last?.state === "failed" && <Card title="No answer" action={button}><p className="text-[15px] font-semibold leading-relaxed">{last.problem} The result of the fixed rules is not affected.</p></Card>}
      </div>
      {r && last && (
        <>
          <Card title="What happened, in the words of the AI agent" note={`Written by ${last.model} on ${utc(last.at)} from the saved evidence${last.investigationId !== newest ? " of an earlier investigation" : ""}. It can be wrong.`} action={button}>
            <p className="max-w-[75ch] text-[17px] leading-relaxed">{r.summary}</p>
            {r.affected.length > 0 && <p className="mt-3 text-[15px]"><b>Affected:</b> {r.affected.join(", ")}</p>}
            <p className="mt-4 rounded-lg bg-ui-well px-4 py-3 text-[15px] font-semibold">{AGREES[r.agreement]}</p>
          </Card>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <Card title="Likely cause">
              {!r.causes.length && <p className="text-[15px]">It names no cause: the data does not show one.</p>}
              <ul className="space-y-5 text-[15px] leading-relaxed">
                {r.causes.map((c) => (
                  <li key={c.service} className="break-words border-t border-ui-line pt-5 first:border-0 first:pt-0">
                    <p className="flex flex-wrap items-center gap-2"><b className="font-display text-[1.375rem] leading-tight">{c.service}</b><Pill>{c.kind}</Pill><Pill>Confidence {c.confidence}</Pill></p>
                    <p className="mt-2">{c.why}</p>
                    {!c.supported && <p className="mt-2 font-semibold">! No saved evidence about this service was named, so treat it as a guess.</p>}
                    {c.evidence.length > 0 && <details className="mt-3"><summary className="w-fit cursor-pointer font-semibold">Evidence ({c.evidence.length})</summary><ul className="mt-2 space-y-2">{c.evidence.map((e) => <li key={e.id}>{e.text} {kindOf(e.id) !== "Evidence" && e.id[0] !== "G" ? <Cite ids={[e.id]} run={{ incidentId: id, runId: last.investigationId }} /> : <span className="font-mono-ui text-[13px] text-ui-ink2">{e.id}</span>}</li>)}</ul></details>}
                  </li>
                ))}
              </ul>
              {r.namesChange && <p className="mt-4 rounded-lg bg-[var(--color-warning-muted)] px-4 py-3 text-[15px] text-[var(--color-on-warning-muted)]"><b>The code change is a hint, not a proof.</b> A person has to check it.</p>}
              {!!r.numbers?.length && <p className="mt-4 break-words rounded-lg bg-[var(--color-warning-muted)] px-4 py-3 text-[15px] text-[var(--color-on-warning-muted)]"><b>! Check these numbers.</b> AEGIS did not find them in the evidence: {r.numbers.join(", ")}.</p>}
            </Card>
            <Card title="What to do next">
              {!r.steps.length && <p className="text-[15px]">No steps were suggested.</p>}
              <ol className="space-y-4 text-[15px] leading-relaxed">
                {r.steps.map((s, i) => <li key={s.what} className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-3"><span aria-hidden="true" className="figure grid h-7 w-7 place-items-center rounded-full border border-ui-line2 text-sm font-semibold">{i + 1}</span><span className="min-w-0"><b>{s.what}</b> {s.needsApproval && <Pill tone="warn">Needs approval</Pill>}<span className="block text-ui-ink2">{s.why}</span></span></li>)}
              </ol>
            </Card>
          </div>
          {r.missing.length > 0 && <Card title="Missing data"><ul className="list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed">{r.missing.map((m) => <li key={m}>{m}</li>)}</ul></Card>}
          <p className="text-sm leading-relaxed text-ui-ink2">The evidence lines come from the stored data, the other sentences from the AI model. It cannot change anything.{r.removed > 0 && ` ${r.removed} reference(s) that do not exist were removed.`}</p>
        </>
      )}
      {privacy}
    </section>
  );
}
