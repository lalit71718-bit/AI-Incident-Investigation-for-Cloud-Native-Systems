"use client";

import { useCallback, useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import { RELATION, utc, type Compared, type Related, type RelatedList, type RelReason } from "@/lib/workbenchView";
import type { Incident } from "./workbench/incident";
import { Cite } from "./SavedEvidence";
import { capital, Card, Pill } from "./workbench/ui";

const muted = "text-ui-ink2";
type Runs = Record<string, string | null> | undefined;

function Why({ title, rows, runs, here }: { title: string; rows: RelReason[]; runs: Runs; here: string }) {
  return (
    <div className="min-w-0">
      <h4 className="text-[15px] font-semibold">{title}</h4>
      {!rows.length && <p className={`mt-2 text-[15px] ${muted}`}>Nothing found in the saved evidence.</p>}
      <ul className="mt-2 space-y-3 text-[15px] leading-relaxed">{rows.map((r, i) => (
        <li key={i} className="break-words">{r.points ? <span className="figure mr-2 font-semibold text-ui-good">+{r.points}</span> : null}{r.text}
          <span className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm">{Object.entries(r.evidence).sort(([x]) => (x === here ? -1 : 1)).map(([id, items]) => { const runId = runs?.[id]; return items.length > 0 && runId ? <span key={id}><span className={muted}>{id === here ? "This incident" : "The other one"}</span> <Cite ids={items} run={{ incidentId: id, runId }} label={`Evidence in ${id === here ? "this" : "the other"} incident`} /></span> : null; })}</span></li>
      ))}</ul>
    </div>
  );
}

const words = (relation: string) => { const [first, rest] = (RELATION[relation] ?? relation).split(" · "); return capital(first.toLowerCase()) + (rest ? `, ${rest.toLowerCase()}` : ""); };
const Relation = ({ relation, points }: { relation: string; points: number }) => (
  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5"><Pill tone={relation === "duplicate" || relation === "shared cause" ? "warn" : "quiet"} sign="">{words(relation)}</Pill><span className="text-[15px]"><b className="figure">{points}</b> of 100 likeness points</span></div>
);

function Pair({ r, here, canDecide, busy, onAct, onOpen }: { r: Related; here: string; canDecide: boolean; busy: boolean; onAct: (r: Related, action: string, note: string) => void; onOpen: (id: string) => void }) {
  const [note, setNote] = useState("");
  return (
    <li className="panel min-w-0 p-5 md:p-6">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0"><h3 className="break-words text-[17px] font-semibold leading-snug">{r.incident.title}</h3><p className={`mt-1 text-sm ${muted}`}>{utc(r.incident.start)} to {r.incident.end ? utc(r.incident.end) : "now"}, {r.incident.id}</p></div>
        <Relation relation={r.relation} points={r.points} />
      </div>
      {r.rejectedBefore > 0 && r.state === "suggested" && <p className="mt-3 text-[15px] font-semibold">New evidence after a rejection</p>}
      <p className="mt-3 max-w-[80ch] text-[15px] leading-relaxed">{r.meaning}</p>
      {r.warnings.map((w) => <p key={w} role="note" className="mt-3 rounded-lg bg-ui-well px-4 py-3 text-[15px] font-semibold">Outdated: {w}</p>)}
      <details className="mt-4 text-[15px]" open={r.state === "suggested"}><summary className="w-fit cursor-pointer font-semibold">Reasons and evidence</summary>
        <div className="mt-4 grid gap-x-10 gap-y-6 md:grid-cols-2"><Why title="What is the same" rows={r.same} runs={r.investigations} here={here} /><Why title="What is different" rows={r.different} runs={r.investigations} here={here} /></div>
        <p className={`mt-4 text-sm ${muted}`}>{r.note}</p>
      </details>
      {r.decidedBy && <p className="mt-4 text-[15px]"><b>{r.state === "accepted" ? "Accepted" : "Rejected"}</b> by {r.decidedBy}, {utc(r.decidedAt)}.</p>}
      <div className="mt-5 flex flex-wrap items-end gap-2 border-t border-ui-line pt-4">
        {canDecide && r.state === "suggested" && <>
          <label className="min-w-[12rem] flex-1 text-sm font-semibold">Note (optional)<input value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} className="mt-1.5 min-h-11 w-full rounded-lg border border-ui-line2 bg-ui-field px-3 py-2 text-[15px] font-normal outline-none focus:ring-2 focus:ring-ui-focus" /></label>
          <button type="button" disabled={busy} onClick={() => onAct(r, "accept", note)} aria-label={`Accept the relationship with ${r.incident.title}`} className="btn-primary !min-h-11 text-sm">Accept</button>
          <button type="button" disabled={busy} onClick={() => onAct(r, "reject", note)} aria-label={`Reject the relationship with ${r.incident.title}`} className="btn-secondary !min-h-11 text-sm">Reject</button>
        </>}
        {canDecide && r.state !== "suggested" && <button type="button" disabled={busy} onClick={() => onAct(r, "reopen", "")} aria-label={`Reopen the decision about ${r.incident.title}`} className="btn-secondary !min-h-11 text-sm">Reopen</button>}
        <button type="button" onClick={() => onOpen(r.incident.id)} className="btn-secondary !min-h-11 text-sm">Open this incident</button>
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
    <div className="grid gap-6 [&>*]:min-w-0">
      <p className={`max-w-[80ch] text-[15px] leading-relaxed ${muted}`}>AEGIS compares the saved evidence of this company&apos;s incidents and only suggests. Likeness is no proof of a shared cause. Accepting merges, closes and deletes nothing.</p>
      {!canDecide && <p className="text-[15px]">Your role{role ? ` (${role})` : ""} can read this, but not decide.</p>}
      {error && <p role="alert" className="rounded-xl border border-ui-bad bg-ui-panel px-4 py-3 text-[15px] font-semibold">{error}</p>}
      {done && <p role="status" className="rounded-xl bg-[var(--color-success-muted)] px-4 py-3 text-[15px] font-semibold text-[var(--color-on-success-muted)]">{done}</p>}
      {!data && !error && <p role="status" className="text-[15px]">Loading…</p>}
      {data?.repeatedPattern && <p role="note" className="rounded-xl bg-ui-well px-4 py-3 text-[15px] leading-relaxed">{data.repeatedPattern.text}</p>}
      {lists.map(([title, rows, none]) => (rows.length > 0 || none) && (
        <section key={title} aria-label={title}>
          <h2 className="mb-3 text-[17px] font-semibold">{title} ({rows.length})</h2>
          {rows.length ? <ul className="grid gap-4 [&>*]:min-w-0">{rows.map((r) => <Pair key={`${r.incident.id}-${r.revision}`} r={r} here={incident.id} canDecide={canDecide} busy={busy} onAct={act} onOpen={onOpen} />)}</ul> : <p className="panel px-5 py-5 text-[15px] leading-relaxed md:px-6">{none}</p>}
          {title === "Suggestions" && data!.moreSuggestions > 0 && <p className={`mt-3 text-sm ${muted}`}>{data!.moreSuggestions} weaker suggestion(s) follow when these are decided.</p>}
        </section>
      ))}
      <Card title="Compare with any other incident" note="The comparison is only shown. Nothing is saved." aria-label="Compare">
        {others.length ? (
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); compare(); }}>
            <label className="min-w-[14rem] flex-1 text-sm font-semibold">Other incident<select required value={other} onChange={(e) => { setOther(e.target.value); setCompared(null); }} className="mt-1.5 min-h-11 w-full min-w-0 rounded-lg border border-ui-line2 bg-ui-field px-3 py-2 text-[15px] font-normal outline-none focus:ring-2 focus:ring-ui-focus"><option value="" disabled>Choose</option>{others.map((o) => <option key={o.id} value={o.id}>{o.title} ({utc(o.scope!.start)})</option>)}</select></label>
            <button type="submit" disabled={busy || !other} className="btn-secondary !min-h-11 text-sm">Compare</button>
          </form>
        ) : <p className={`text-[15px] ${muted}`}>There is no other incident with stored telemetry.</p>}
        {compared && (
          <div role="status" className="mt-5 border-t border-ui-line pt-5" data-testid="compared">
            {compared.comparable ? <>
              <Relation relation={compared.relation!} points={compared.points} />
              <p className="mt-3 max-w-[80ch] text-[15px] leading-relaxed">{compared.meaning}</p>
              <div className="mt-5 grid gap-x-10 gap-y-6 md:grid-cols-2"><Why title="What is the same" rows={compared.same} runs={compared.investigations} here={incident.id} /><Why title="What is different" rows={compared.different} runs={compared.investigations} here={incident.id} /></div>
              <p className={`mt-4 text-sm ${muted}`}>{compared.note} This comparison was not saved.</p>
            </> : <><p className="text-[17px] font-semibold">These two cannot be compared.</p><ul className="mt-2 list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed">{compared.why?.map((w) => <li key={w}>{w}</li>)}</ul></>}
          </div>
        )}
      </Card>
    </div>
  );
}
