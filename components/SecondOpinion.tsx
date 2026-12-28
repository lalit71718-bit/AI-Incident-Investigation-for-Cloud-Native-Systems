"use client";

import { useState } from "react";
import type { makeApi } from "@/lib/api";
import { AGREEMENT, FAILURE, OPINION_CHECK, utc, type Opinion, type SavedRun } from "@/lib/workbenchView";
import { Cite } from "./SavedEvidence";

const muted = "text-[rgba(5,5,5,0.68)]";

function Warning({ invented, figures }: { invented: string[]; figures: string[] }) {
  if (!invented.length && !figures.length) return null;
  return (
    <p role="note" className="mt-2 break-words rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm">
      {invented.length > 0 && <><b>Not in the evidence:</b> Gemini cited {invented.join(", ")}, which it was never given. </>}
      {figures.length > 0 && <><b>Check the numbers:</b> {figures.join(" ")}</>}
    </p>
  );
}

function Answer({ o, onUse }: { o: Opinion; onUse?: (service: string, cause: string) => void }) {
  const a = o.opinion;
  const look = AGREEMENT[o.state === "answered" ? o.agreement?.result ?? "" : ""] ?? { label: o.state === "failed" ? "NO ANSWER" : "ANSWER NOT USABLE", good: false };
  return (
    <div className="mt-3" data-testid="opinion">
      <span className={`badge ${look.good ? "badge-ink" : "!border-dashed !bg-transparent"}`}>{look.label}</span>
      <p className="mt-2 break-words text-sm font-semibold">{o.agreement?.text ?? o.error}</p>
      {!a && <p className="mt-1 text-sm">The result of the rules above does not depend on it.</p>}
      {a && <>
        {a.causes.map((c) => (
          <div key={c.service + c.failure} className="mt-3 rounded-xl border border-[rgba(5,5,5,0.15)] p-3">
            <p className="break-words text-sm font-bold">{c.service} {FAILURE[c.failure] ?? FAILURE.other}</p>
            <p className="mt-1 flex flex-wrap gap-2"><span className={`badge !tracking-wide ${c.status === "supported" ? "" : "!border-dashed !bg-transparent"}`}>{OPINION_CHECK[c.status]}</span><span className="badge !tracking-wide">GEMINI SAYS: {c.confidence.toUpperCase()} CONFIDENCE</span></p>
            <p className="mt-2 break-words text-sm">{c.explanation} <Cite ids={c.evidence} /></p>
            {!c.known && <p className="mt-2 text-sm font-semibold">No service with this name is in the evidence.</p>}
            <Warning invented={c.invented} figures={c.figures} />
            {onUse && c.status !== "unsupported" && !o.agreement?.rules.causes.some(([s]) => s === c.service) && (
              <button type="button" onClick={() => onUse(c.service, `${c.service} ${FAILURE[c.failure] ?? FAILURE.other}`)} className="btn-secondary mt-3 !px-4 !py-2 text-xs">Enter this cause myself</button>
            )}
          </div>
        ))}
        {a.summary && <p className="mt-3 break-words text-sm">{a.summary} <Cite ids={a.evidence} /></p>}
        <Warning invented={a.invented} figures={a.figures} />
        {a.doubts.length > 0 && <><h4 className="mt-3 text-xs font-bold tracking-widest">DOUBTS</h4><ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{a.doubts.map((d, i) => <li key={i} className="break-words">{d.text} {d.evidence.length ? <Cite ids={d.evidence} /> : <span className={`text-xs ${muted}`}>(no evidence given)</span>}<Warning invented={d.invented} figures={d.figures} /></li>)}</ul></>}
        {a.nextCheck && <p className="mt-3 break-words text-sm"><b>What to check next:</b> {a.nextCheck}</p>}
      </>}
      <p className={`mt-3 break-words text-xs ${muted}`}>
        {o.servedModel ?? `${o.model} (asked for)`} · {o.sent.items} of {o.sent.available} evidence lines sent · {o.tokensIn === null ? "tokens not reported" : `${o.tokensIn.toLocaleString("en")} tokens in, ${(o.tokensOut ?? 0).toLocaleString("en")} out${o.tokensThinking ? `, ${o.tokensThinking.toLocaleString("en")} for thinking` : ""}`} · {(o.latencyMs / 1000).toFixed(1)} s
        {o.retries > 0 && ` · ${o.retries} repeated`} · asked by {o.by}, {utc(o.at)}
      </p>
    </div>
  );
}

/** Gemini judges the saved evidence of one run without knowing the answer of the rules. It confirms nothing; a person decides. */
export function SecondOpinion({ api, incidentId, saved, canAsk, onAnswer, onUse }: {
  api: ReturnType<typeof makeApi>; incidentId: string; saved: SavedRun; canAsk: boolean; onAnswer: (runId: string, o: Opinion) => void; onUse?: (service: string, cause: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [newest, ...earlier] = saved.opinions ?? [];
  const g = saved.gemini;
  if (!g) return null; // the API is still an earlier version

  async function ask() {
    setBusy(true);
    setError("");
    try {
      onAnswer(saved.run.id, (await api.send("POST", `/api/incidents/${encodeURIComponent(incidentId)}/runs/${saved.run.id}/opinion`)).opinion);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const left = g.mostPerRun - (saved.opinions?.length ?? 0);
  return (
    <section id="second-opinion" aria-label="Second opinion of Gemini" className="mt-6 min-w-0 rounded-2xl border-2 border-[#e048c4] p-4">
      <h3 className="text-xs font-bold tracking-widest">SECOND OPINION · GEMINI (AI MODEL)</h3>
      <p className={`mt-1 text-sm ${muted}`}>Gemini judges the same evidence and is not told what the rules found. AEGIS then checks every item it cites. It confirms nothing: you decide.</p>
      {!g.available ? <p className="mt-3 text-sm">Gemini is not set up on this server (no key). The result above does not need it.</p>
        : !canAsk ? !newest && <p className="mt-3 text-sm">Nobody has asked yet. Your role can read opinions, but not ask for one.</p>
        : left < 1 ? <p className="mt-3 text-sm">Gemini was asked {g.mostPerRun} times about this investigation. Investigate again to ask more.</p>
        : <div className="mt-3 flex flex-wrap items-center gap-3">
            <button type="button" onClick={ask} disabled={busy} className={`${newest ? "btn-secondary" : "btn-primary"} !px-5 !py-2.5 text-sm disabled:opacity-60`}>{busy ? "Gemini is reading…" : newest ? "Ask Gemini again" : "Ask Gemini"}</button>
            <span className={`min-w-0 text-xs ${muted}`}>{busy ? "This can take up to a minute. You can go on working." : `Sends the saved evidence, with secrets removed, to Google (${g.model}). With a free key, Google may use it to improve its products.`}</span>
          </div>}
      <div role="status">{error && <p className="mt-3 text-sm font-semibold">{error}</p>}</div>
      {newest && <Answer key={newest.id} o={newest} onUse={onUse} />}
      {earlier.length > 0 && <details className="mt-3 text-sm"><summary className="cursor-pointer text-xs font-semibold">{earlier.length} earlier {earlier.length === 1 ? "opinion" : "opinions"}</summary>{earlier.map((o) => <Answer key={o.id} o={o} />)}</details>}
    </section>
  );
}
