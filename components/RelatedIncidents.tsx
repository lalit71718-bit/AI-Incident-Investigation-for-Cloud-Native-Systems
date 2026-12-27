"use client";

import { useCallback, useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import { RELATION, utc, type Compared, type Related, type RelatedList, type RelReason } from "@/lib/workbenchView";
import type { Incident } from "./IncidentOverview";
import { Cite } from "./SavedEvidence";

const muted = "text-[rgba(5,5,5,0.68)]";
const small = "!px-4 !py-2 text-xs disabled:opacity-60";
type Runs = Record<string, string | null> | undefined;

function Why({ title, rows, runs, here }: { title: string; rows: RelReason[]; runs: Runs; here: string }) {
  return (
    <div className="min-w-0">
      <h4 className="text-xs font-bold tracking-widest">{title}</h4>
      {!rows.length && <p className={`mt-1 text-sm ${muted}`}>Nothing found in the saved evidence.</p>}
      <ul className="mt-1 space-y-2 text-sm">{rows.map((r, i) => (
        <li key={i} className="break-words">{r.points ? <span className="font-mono-ui mr-1.5 text-xs font-semibold">+{r.points}</span> : null}{r.text}
          <span className="mt-0.5 flex flex-wrap gap-x-3 gap-y-1 text-xs">{Object.entries(r.evidence).sort(([x]) => (x === here ? -1 : 1)).map(([id, items]) => { const runId = runs?.[id]; return items.length > 0 && runId ? <span key={id}><span className={muted}>{id === here ? "This incident" : "The other one"}</span> <Cite ids={items} run={{ incidentId: id, runId }} label={`Evidence in ${id === here ? "this" : "the other"} incident`} /></span> : null; })}</span></li>
      ))}</ul>
    </div>
  );
}

function Badge({ relation }: { relation: string }) {
  const look = relation === "duplicate" ? "badge-ink" : relation === "unrelated" ? "!border-dashed !bg-transparent" : relation === "similar" ? "!bg-transparent" : "";
  return <span className={`badge ${look} !tracking-wide`}>{RELATION[relation] ?? relation}</span>;
}

function Card({ r, here, canDecide, busy, onAct, onOpen }: { r: Related; here: string; canDecide: boolean; busy: boolean; onAct: (r: Related, action: string, note: string) => void; onOpen: (id: string) => void }) {
  const [note, setNote] = useState("");
  return (
    <li className="rounded-2xl border border-[rgba(5,5,5,0.15)] p-4">
      <div className="flex flex-wrap items-center gap-2"><Badge relation={r.relation} /><span className="text-xs font-semibold">{r.points} of 100 likeness points</span>{r.rejectedBefore > 0 && r.state === "suggested" && <span className="badge !tracking-wide">NEW EVIDENCE AFTER A REJECTION</span>}</div>
      <p className="mt-2 break-words text-sm font-bold">{r.incident.title} <span className={`block text-xs font-normal ${muted}`}>{utc(r.incident.start)} to {r.incident.end ? utc(r.incident.end) : "now"} · {r.incident.id}</span></p>
      <p className="mt-1 text-sm">{r.meaning}</p>
      {r.warnings.map((w) => <p key={w} role="note" className="mt-2 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-xs font-semibold">Outdated: {w}</p>)}
      <details className="mt-3" open={r.state === "suggested"}><summary className="cursor-pointer text-xs font-semibold">Reasons and evidence</summary>
        <div className="mt-3 grid gap-4 md:grid-cols-2"><Why title="WHAT IS THE SAME" rows={r.same} runs={r.investigations} here={here} /><Why title="WHAT IS DIFFERENT" rows={r.different} runs={r.investigations} here={here} /></div>
        <p className={`mt-3 text-xs ${muted}`}>{r.note}</p>
      </details>
      {r.decidedBy && <p className="mt-3 text-sm"><b>{r.state === "accepted" ? "Accepted" : "Rejected"}</b> by {r.decidedBy}, {utc(r.decidedAt)}.</p>}
      <div className="mt-3 flex flex-wrap items-end gap-2">
        {canDecide && r.state === "suggested" && <>
          <label className="min-w-[12rem] flex-1 text-xs font-semibold">Note (optional)<input value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} className="mt-1 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#fffdf6] px-3 py-2 text-sm font-normal outline-none focus:ring-2 focus:ring-[#e048c4]" /></label>
          <button type="button" disabled={busy} onClick={() => onAct(r, "accept", note)} aria-label={`Accept the relationship with ${r.incident.title}`} className={`btn-primary ${small}`}>Accept</button>
          <button type="button" disabled={busy} onClick={() => onAct(r, "reject", note)} aria-label={`Reject the relationship with ${r.incident.title}`} className={`btn-ink ${small}`}>Reject</button>
        </>}
        {canDecide && r.state !== "suggested" && <button type="button" disabled={busy} onClick={() => onAct(r, "reopen", "")} aria-label={`Reopen the decision about ${r.incident.title}`} className={`btn-secondary ${small}`}>Reopen</button>}
        <button type="button" onClick={() => onOpen(r.incident.id)} className={`btn-secondary ${small}`}>Open this incident</button>
      </div>
    </li>
  );
}

/** Suggestions of AEGIS and decisions of people. The server decides who may decide and refuses a decision about something that has changed. */
export function RelatedIncidents({ api, incident, others, canDecide, role, tick, onOpen, onDecided }: {
  api: ReturnType<typeof makeApi>; incident: Incident; others: Incident[]; canDecide: boolean; role?: string; tick: string; onOpen: (id: string) => void; onDecided: () => void;
}) {
  const base = `/api/incidents/${encodeURIComponent(incident.id)}/related`;
  const [data, setData] = useState<RelatedList | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [other, setOther] = useState("");
  const [compared, setCompared] = useState<Compared | null>(null);
  const load = useCallback(() => api.get(base).then((d) => setData(d)), [api, base]);
  useEffect(() => {
    let current = true;
    api.get(base).then((d) => { if (current) setData(d); }, (e) => { if (current) setError((e as Error).message); });
    return () => { current = false; };
  }, [api, base, tick]);

  async function act(r: Related, action: string, note: string) {
    setBusy(true);
    setError("");
    setDone("");
    try {
      await api.send("POST", `${base}/${encodeURIComponent(r.incident.id)}`, { action, revision: r.revision, note });
      setDone(`${{ accept: "Accepted", reject: "Rejected", reopen: "Reopened" }[action]} and written to the audit log of both incidents. Nothing was merged, closed or deleted.`);
      onDecided();
    } catch (e) {
      setError((e as { status?: number }).status === 409 ? `${(e as Error).message} The list below was loaded again; nothing was decided.` : (e as Error).message);
    }
    await load().catch(() => {});
    setBusy(false);
  }

  async function compare() {
    setBusy(true);
    setError("");
    setCompared(null);
    try { setCompared(await api.get(`${base}/${encodeURIComponent(other)}`)); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }

  const lists: [string, Related[], string][] = data ? [["Suggestions", data.suggestions, "No suggestion. This means that nothing alike was found, not that there is no connection."], ["Accepted", data.accepted, ""], ["Rejected", data.rejected, ""]] : [];
  return (
    <>
      <h2 className="panel-header font-display text-xl">Related incidents</h2>
      <p className={`mt-1 max-w-3xl text-xs ${muted}`}>AEGIS compares the saved evidence of this company&apos;s incidents and only suggests. Likeness is no proof of a shared cause. Accepting merges, closes and deletes nothing.</p>
      {!canDecide && <p className="mt-3 text-sm">Your role{role ? ` (${role})` : ""} can read this, but not decide.</p>}
      {error && <p role="alert" className="mt-3 text-sm font-semibold">{error}</p>}
      {done && <p role="status" className="mt-3 text-sm font-semibold">{done}</p>}
      {!data && !error && <p role="status" className="mt-3 text-sm">Loading…</p>}
      {data?.repeatedPattern && <p role="note" className="mt-3 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm">{data.repeatedPattern.text}</p>}
      {lists.map(([title, rows, none]) => (rows.length > 0 || none) && (
        <section key={title} aria-label={title} className="mt-4">
          <h3 className="text-sm font-bold">{title} ({rows.length})</h3>
          {rows.length ? <ul className="mt-2 grid gap-3">{rows.map((r) => <Card key={`${r.incident.id}-${r.revision}`} r={r} here={incident.id} canDecide={canDecide} busy={busy} onAct={act} onOpen={onOpen} />)}</ul> : <p className={`mt-1 text-sm ${muted}`}>{none}</p>}
          {title === "Suggestions" && data!.moreSuggestions > 0 && <p className={`mt-2 text-xs ${muted}`}>{data!.moreSuggestions} weaker suggestion(s) follow when these are decided.</p>}
        </section>
      ))}
      <section aria-label="Compare" className="mt-5 border-t border-[rgba(5,5,5,0.09)] pt-4">
        <h3 className="text-sm font-bold">Compare with any other incident</h3>
        {others.length ? (
          <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); compare(); }}>
            <label className="min-w-0 flex-1 text-xs font-semibold">Incident<select required value={other} onChange={(e) => { setOther(e.target.value); setCompared(null); }} className="mt-1 w-full min-w-0 rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#fffdf6] px-3 py-2 text-sm font-normal outline-none focus:ring-2 focus:ring-[#e048c4]"><option value="" disabled>Choose</option>{others.map((o) => <option key={o.id} value={o.id}>{o.title} ({utc(o.scope!.start)})</option>)}</select></label>
            <button type="submit" disabled={busy || !other} className={`btn-secondary ${small}`}>Compare</button>
          </form>
        ) : <p className={`mt-1 text-sm ${muted}`}>There is no other incident with stored telemetry.</p>}
        {compared && (
          <div role="status" className="mt-3 rounded-2xl border border-[rgba(5,5,5,0.15)] p-4" data-testid="compared">
            {compared.comparable ? <>
              <div className="flex flex-wrap items-center gap-2"><Badge relation={compared.relation!} /><span className="text-xs font-semibold">{compared.points} of 100 likeness points</span></div>
              <p className="mt-2 text-sm">{compared.meaning}</p>
              <div className="mt-3 grid gap-4 md:grid-cols-2"><Why title="WHAT IS THE SAME" rows={compared.same} runs={compared.investigations} here={incident.id} /><Why title="WHAT IS DIFFERENT" rows={compared.different} runs={compared.investigations} here={incident.id} /></div>
              <p className={`mt-3 text-xs ${muted}`}>{compared.note} This comparison was not saved.</p>
            </> : <><p className="text-sm font-bold">These two cannot be compared.</p><ul className="mt-1 list-disc pl-5 text-sm">{compared.why?.map((w) => <li key={w}>{w}</li>)}</ul></>}
          </div>
        )}
      </section>
    </>
  );
}
