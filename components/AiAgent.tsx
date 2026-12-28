"use client";

import { useCallback, useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import { utc } from "@/lib/workbenchView";

type Report = {
  summary: string; affected: string[]; missing: string[]; removed: number; namesChange: boolean; numbers?: string[]; agreement: string; tools?: string[];
  causes: { service: string; kind: string; confidence: string; why: string; supported: boolean; evidence: { id: string; text: string }[] }[];
  steps: { what: string; why: string; needsApproval: boolean }[];
};
type State = { whyNot: string | null; last: { id: string; state: "running" | "done" | "failed"; problem: string | null; at: string; model: string; requests: number; investigationId: string; report: Report | null } | null };

const muted = "text-[rgba(5,5,5,0.68)]";
const AGREES: Record<string, string> = {
  same: "✓ The fixed rules name the same cause.", partly: "The fixed rules agree in part.", different: "! The fixed rules name another cause. Check both.",
  "only the agent": "The fixed rules name no cause.", "only the rules": "! It names no cause, but the fixed rules do. Look at the investigation.", "both open": "The fixed rules name no cause either.",
};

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
  return (
    <section id="ai-agent" aria-labelledby="agent-title" className="panel min-w-0 p-6 xl:col-span-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="agent-title" className="font-display text-xl">AI agent: what happened and what to do</h2>
        {state && !state.whyNot && canAsk && !running && <button type="button" disabled={busy || !newest} onClick={ask} className={`${r ? "btn-secondary" : "btn-primary"} !px-4 !py-2 text-xs disabled:opacity-60`}>{last ? "Ask again" : "Ask the AI agent"}</button>}
      </div>
      {error && <p role="alert" className="mt-3 text-sm font-semibold">{error}</p>}
      <div aria-live="polite">
        {!state && <p className="mt-3 text-sm">Loading…</p>}
        {state?.whyNot && !r && <p className="mt-3 text-sm">{state.whyNot}</p>}
        {state && !state.whyNot && !last && <p className={`mt-3 text-sm ${muted}`}>{newest ? "It reads the saved evidence of the investigation, names a likely cause and writes the next steps." : "Run an investigation first. The AI agent reads its saved evidence."}</p>}
        {running && <p className="mt-3 text-sm"><span className="badge mr-2">… Working</span>It reads the metrics, traces, logs and code changes. This takes up to two minutes.</p>}
        {last?.state === "failed" && <p className="mt-3 text-sm font-semibold">{last.problem} The result of the fixed rules is not affected.</p>}
      </div>
      {r && last && (
        <>
          <p className="mt-3 max-w-3xl text-base leading-relaxed">{r.summary}</p>
          {r.affected.length > 0 && <p className="mt-2 text-sm"><b>Affected:</b> {r.affected.join(", ")}</p>}
          <div className="mt-5 grid gap-6 lg:grid-cols-2">
            <div className="min-w-0">
              <h3 className="text-sm font-bold">Likely cause</h3>
              {!r.causes.length && <p className="mt-1 text-sm">It names no cause: the data does not show one.</p>}
              <ul className="mt-2 space-y-3 text-sm">
                {r.causes.map((c) => (
                  <li key={c.service} className="break-words rounded-xl border border-[rgba(5,5,5,0.15)] px-3 py-2">
                    <b>{c.service}</b> · {c.kind} <span className="badge ml-1">Confidence {c.confidence}</span>
                    <p className="mt-1">{c.why}</p>
                    {!c.supported && <p className="mt-1 font-semibold">! No saved evidence about this service was named, so treat it as a guess.</p>}
                    {c.evidence.length > 0 && <details className="mt-1 text-xs"><summary className="cursor-pointer underline">Evidence ({c.evidence.length})</summary><ul className="mt-1 list-disc space-y-1 pl-5">{c.evidence.map((e) => <li key={e.id}>{e.text} <span className={`font-mono-ui ${muted}`}>{e.id}</span></li>)}</ul></details>}
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-sm font-semibold">{AGREES[r.agreement]}</p>
              {r.namesChange && <p className="mt-2 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm"><b>The code change is a hint, not a proof.</b> A person has to check it.</p>}
              {!!r.numbers?.length && <p className="mt-2 break-words rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm"><b>! Check these numbers.</b> AEGIS did not find them in the evidence: {r.numbers.join(", ")}.</p>}
            </div>
            <div className="min-w-0">
              <h3 className="text-sm font-bold">What to do next</h3>
              {!r.steps.length && <p className="mt-1 text-sm">No steps were suggested.</p>}
              <ol className="mt-2 list-decimal space-y-2 pl-5 text-sm">
                {r.steps.map((s) => <li key={s.what}><b>{s.what}</b> {s.needsApproval && <span className="badge ml-1">Needs approval</span>}<br /><span className={muted}>{s.why}</span></li>)}
              </ol>
              {r.missing.length > 0 && <><h3 className="mt-4 text-sm font-bold">Missing data</h3><ul className="mt-1 list-disc pl-5 text-sm">{r.missing.map((m) => <li key={m}>{m}</li>)}</ul></>}
            </div>
          </div>
          <p className={`mt-4 text-xs ${muted}`}>Written by {last.model} on {utc(last.at)} from the saved evidence{last.investigationId !== newest && " of an earlier investigation"}. It can be wrong. The evidence lines come from the stored data, the other sentences from the AI model. It cannot change anything.{r.removed > 0 && ` ${r.removed} reference(s) that do not exist were removed.`}</p>
        </>
      )}
      {state && !state.whyNot && <p className={`mt-2 text-xs ${muted}`}>The evidence goes to Google Gemini on a free tier, where Google may use it to improve its products. Only synthetic test data is sent, without names of people.</p>}
    </section>
  );
}
