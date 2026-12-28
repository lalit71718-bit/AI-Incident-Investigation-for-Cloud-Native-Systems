"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { makeApi } from "@/lib/api";
import { evidenceSize } from "@/lib/telemetryView";
import { describe, itemsOf, kindOf, originals, TABLES, utc, utcTime, type Item, type SavedRun } from "@/lib/workbenchView";
import { Diff } from "./Diff";
import { Received, TraceView } from "./Telemetry";
import { capital, Card, Empty, Fact, Table } from "./workbench/ui";

type Api = ReturnType<typeof makeApi>;
type Target = { incidentId: string; runId: string; id: string };
const muted = "text-ui-ink2";
const small = "!px-3 !py-1.5 text-xs";
const GONE = "This record is no longer stored: telemetry is deleted after a few days. What the investigation used is still in the saved evidence, with the checksum of the original.";

const Open = createContext<(t: Target) => void>(() => {});
const RunRef = createContext<{ incidentId: string; runId: string } | null>(null);

/** Everything inside can open a saved item. Runs that are already loaded are used again; others are asked from the server, which checks the company. */
export function EvidenceProvider({ api, incidentId, saved, children }: { api: Api; incidentId: string; saved: SavedRun | null; children: ReactNode }) {
  const [target, setTarget] = useState<Target | null>(null);
  const here = useMemo(() => (saved ? { incidentId, runId: saved.run.id } : null), [incidentId, saved]);
  return (
    <Open value={setTarget}>
      <RunRef value={here}>{children}</RunRef>
      {target && <ItemDialog api={api} target={target} saved={saved?.run.id === target.runId ? saved : null} onClose={() => setTarget(null)} />}
    </Open>
  );
}

/** Links from a statement to the saved items behind it. `run` names another run than the one on the page. */
export function Cite({ ids, run, label = "Evidence" }: { ids: string[]; run?: { incidentId: string; runId: string }; label?: string }) {
  const open = useContext(Open), here = useContext(RunRef);
  const [all, setAll] = useState(false);
  const to = run ?? here;
  if (!ids.length || !to) return null;
  const one = [...new Set(ids)], few = one.length < 3 ? 2 : 1, shown = all ? one : one.slice(0, few);
  return (
    <span className="inline-flex flex-wrap items-center gap-1 align-middle" role="group" aria-label={label}>
      {shown.map((id) => (
        <button key={id} type="button" onClick={() => open({ ...to, id })} title={kindOf(id)} aria-label={`Open evidence ${id}, ${kindOf(id)}`}
          className="font-mono-ui min-h-6 min-w-6 rounded-md border border-ui-line2 bg-ui-panel px-1.5 text-xs font-semibold leading-5 text-ui-ink hover:bg-ui-hover">{id}</button>
      ))}
      {one.length > few && <button type="button" onClick={() => setAll(!all)} aria-expanded={all} aria-label={all ? "Show less evidence" : `Show ${one.length - few} more`} className="min-h-6 min-w-6 rounded-md px-1 text-xs font-semibold text-ui-ink2 hover:bg-ui-hover hover:text-ui-ink">{all ? "less" : `+${one.length - few}`}</button>}
    </span>
  );
}

const HIDDEN = new Set(["id", "ref", "sha256", "examples", "recordId", "diff"]);
const word = (k: string) => k === "p95Ms" ? "95% faster than, ms" : k.replace(/([A-Z0-9]+)/g, " $1").toLowerCase();
const show = (v: unknown): string => (v === null || v === undefined ? "not known" : typeof v === "string" ? (/^\d{4}-\d\d-\d\dT/.test(v) ? utc(v) : v) : Array.isArray(v) ? v.map(show).join(", ") || "none" : typeof v === "object" ? Object.entries(v).map(([k, x]) => `${word(k)}: ${show(x)}`).join("; ") || "none" : String(v));

/** One saved item, and from there the original records and traces. A real dialog: it holds the focus, closes with Escape and gives the focus back. */
function ItemDialog({ api, target, saved, onClose }: { api: Api; target: Target; saved: SavedRun | null; onClose: () => void }) {
  const box = useRef<HTMLDialogElement>(null);
  const [run, setRun] = useState<SavedRun | null>(saved);
  const [error, setError] = useState("");
  const [view, setView] = useState<{ record?: number; trace?: string }>({});
  useEffect(() => { box.current?.showModal(); }, []);
  useEffect(() => {
    if (saved) return;
    let current = true;
    api.get(`/api/incidents/${encodeURIComponent(target.incidentId)}/runs/${target.runId}`).then((d) => { if (current) setRun(d); }, (e) => { if (current) setError((e as Error).message); });
    return () => { current = false; };
  }, [api, saved, target]);
  const content = run?.snapshot?.content;
  const item = useMemo(() => (content ? itemsOf(content).get(target.id) : undefined), [content, target.id]);
  const from = item ? originals(item) : { records: [], traces: [] };
  const sha = item && (item.sha256 ?? (item.ref as { sha256?: string } | undefined)?.sha256);
  const total = (item?.ref as { records?: number } | undefined)?.records;
  return (
    <dialog ref={box} onClose={onClose} onClick={(e) => { if (e.target === box.current) box.current?.close(); }} aria-labelledby="item-title" className="panel m-auto max-h-[88vh] w-[min(900px,calc(100vw-1.5rem))] overflow-auto p-0 backdrop:bg-ui-track">
      <div className="p-5 text-sm md:p-6">
        <div className="flex items-start justify-between gap-3">
          <h2 id="item-title" className="font-display text-lg">{view.record !== undefined ? `Original record ${view.record}` : view.trace ? "Trace" : `${kindOf(target.id)} ${target.id}`}</h2>
          <button type="button" onClick={() => box.current?.close()} className={`btn-ink ${small}`}>Close</button>
        </div>
        {view.record !== undefined ? (
          <div className="mt-3 space-y-3"><button type="button" onClick={() => setView({ trace: view.trace })} className={`btn-secondary ${small}`}>← Back</button><Received api={api} id={view.record} gone={GONE} /></div>
        ) : view.trace ? (
          <div className="mt-3"><p className={`mb-3 text-xs ${muted}`}>As it is stored now. The saved evidence of the investigation does not change.</p><TraceView api={api} id={view.trace} tick={0} back="← Back to the evidence" onBack={() => setView({})} onOpen={(record) => setView({ ...view, record })} /></div>
        ) : (
          <>
            {error && <p role="alert" className="mt-3 font-semibold">{error}</p>}
            {!run && !error && <p role="status" className="mt-3">Loading…</p>}
            {run && !content && <p role="alert" className="mt-3 font-semibold">{run.snapshot ? "The checksum of this saved evidence is wrong. It is not shown." : "This investigation has no saved evidence."}</p>}
            {content && !item && <p role="alert" className="mt-3 font-semibold">This item is not in the saved evidence.</p>}
            {content && item && (
              <>
                <p className="mt-2 break-words font-semibold">{describe(item)}</p>
                {typeof item.diff === "string" && item.diff && <Diff text={item.diff} />}
                <p className={`mt-1 text-xs ${muted}`}>{content.formulas[item.id[0]]}</p>
                <dl className="mt-4 grid gap-x-4 gap-y-1.5 sm:grid-cols-[11rem_minmax(0,1fr)]">
                  {Object.entries(item).filter(([k]) => !HIDDEN.has(k)).map(([k, v]) => <div key={k} className="contents"><dt className={`first-letter:uppercase ${muted}`}>{word(k)}</dt><dd className="font-mono-ui mb-1 break-words text-xs sm:mb-0">{show(v)}</dd></div>)}
                  {typeof sha === "string" && <div className="contents"><dt className={muted}>SHA-256 of the original</dt><dd className="font-mono-ui break-all text-xs">{sha}</dd></div>}
                </dl>
                {(from.records.length > 0 || from.traces.length > 0) && (
                  <div className="mt-4 rounded-xl bg-ui-well p-4">
                    <p className="text-xs font-bold">Original telemetry</p>
                    {typeof total === "number" && total > from.records.length && <p className={`mt-1 text-xs ${muted}`}>{from.records.length} examples of {total.toLocaleString("en")} records. The checksum covers the numbers of all of them.</p>}
                    <div className="mt-2 flex flex-wrap gap-2">
                      {from.records.map((r) => <button key={r} type="button" onClick={() => setView({ record: r })} className={`btn-secondary ${small}`}>Record {r}</button>)}
                      {from.traces.map((t) => <button key={t} type="button" onClick={() => setView({ trace: t })} title={t} className={`btn-secondary ${small}`}>Full trace {t.slice(0, 8)}…</button>)}
                    </div>
                  </div>
                )}
                <p className={`mt-4 text-xs ${muted}`}>Saved evidence of incident {target.incidentId}, investigation {target.runId}.</p>
              </>
            )}
          </>
        )}
      </div>
    </dialog>
  );
}

const FIRST = 25;

/** All saved items of a run: first those behind the selected cause, then every table. */
export function SavedEvidence({ saved, cited, about }: { saved: SavedRun; cited: string[]; about: string | null }) {
  const shot = saved.snapshot, content = shot?.content ?? null;
  const items = useMemo(() => (content ? itemsOf(content) : new Map<string, Item>()), [content]);
  const tabs = useMemo(() => TABLES.map(([, letter, label]) => ({ key: letter, label, rows: [...items.values()].filter((i) => i.id[0] === letter) })).filter((t) => t.rows.length), [items]);
  const [tab, setTab] = useState(cited.length ? "*" : "R");
  const [service, setService] = useState("");
  const [many, setMany] = useState(FIRST);
  const pick = useCallback((t: string) => { setTab(t); setMany(FIRST); }, []);
  const of = (i: Item) => String(i.service ?? i.of ?? i.caller ?? (Array.isArray(i.services) ? i.services.join(", ") : Array.isArray(i.path) ? i.path.join(", ") : Array.isArray(i.origins) ? i.origins.join(", ") : "")) + (i.target ? `, ${i.target}` : "");
  const base = tab === "*" ? cited.map((id) => items.get(id)).filter((i): i is Item => !!i) : tabs.find((t) => t.key === tab)?.rows ?? [];
  const services = [...new Set(content?.services ?? [])].sort();
  const rows = service ? base.filter((i) => of(i).split(", ").includes(service)) : base;
  const when = (i: Item) => (typeof i.time === "string" ? utc(i.time) : typeof i.first === "string" ? `${utc(i.first)} to ${typeof i.last === "string" ? utcTime(i.last) : ""}` : "");
  if (!shot) return <Empty title="This investigation has no saved evidence" />;
  return (
    <div className="grid gap-4">
      <Card aria-label="Checksum">
        <p role={shot.checksumOk ? undefined : "alert"} className={`text-[17px] font-semibold leading-snug ${shot.checksumOk ? "text-ui-good" : "text-ui-bad"}`}>{shot.checksumOk ? "✓ Checksum correct: this evidence was not changed since it was saved." : "✕ Checksum wrong: the saved evidence was changed or damaged. It is not shown and must not be used."}</p>
        <dl className="mt-4 grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-4">
          <Fact name="Telemetry read">{utc(shot.readAt)}</Fact>
          <Fact name="Saved">{utc(shot.savedAt)}</Fact>
          <Fact name="Size">{evidenceSize(shot.bytes)}</Fact>
          <Fact name="Rules">{shot.engine}</Fact>
        </dl>
        <details className="mt-4 text-sm"><summary className="w-fit cursor-pointer font-semibold">How it is protected</summary>
          <p className="mt-2 leading-relaxed text-ui-ink2">The server calculated the checksum again when this page loaded the evidence.</p>
          <p className="font-mono-ui mt-2 break-all text-[13px]">SHA-256 {shot.sha256}{content && <><br />Scoring {content.scoringSha256.slice(0, 12)}…, settings {content.settingsSha256.slice(0, 12)}…</>}</p></details>
      </Card>
      {content && (
        <Card title={tab === "*" ? `Behind the cause${about ? `: ${about}` : ""}` : tabs.find((t) => t.key === tab)?.label ?? "Evidence"} note="Select an item to see its values, its checksum and the original record." flush
          action={<label className="flex items-center gap-2 text-sm font-medium">Service
            <select value={service} onChange={(e) => { setService(e.target.value); setMany(FIRST); }} className="h-9 rounded-lg border border-ui-line2 bg-ui-field px-2 text-sm font-medium outline-none focus:ring-2 focus:ring-ui-focus"><option value="">All</option>{services.map((s) => <option key={s}>{s}</option>)}</select></label>}>
          <div className="grid lg:grid-cols-[15rem_minmax(0,1fr)]">
            <div role="group" aria-label="Kind of evidence" className="no-scrollbar flex gap-1 overflow-x-auto border-ui-line p-3 max-lg:border-b lg:flex-col lg:border-r">
              {[...(cited.length ? [{ key: "*", label: "Behind the cause", rows: cited as unknown[] }] : []), ...tabs].map((t) => (
                <button key={t.key} type="button" aria-pressed={tab === t.key} onClick={() => pick(t.key)} className={`flex min-h-9 shrink-0 items-center justify-between gap-3 rounded-lg px-3 py-1.5 text-left text-sm font-medium ${tab === t.key ? "bg-ui-inv text-ui-oninv" : "hover:bg-ui-hover"}`}><span>{t.label}</span> <span className="figure">({t.rows.length})</span></button>
              ))}
            </div>
            <div className="min-w-0">
              <p role="status" className="px-5 py-2.5 text-sm text-ui-ink2">{rows.length} item(s)</p>
              <Table label="Saved evidence" head={["Item", "What it shows", "Service", "When"]} min="42rem">
                {rows.slice(0, many).map((i) => (
                  <tr key={i.id}><td><Cite ids={[i.id]} /></td><td className="max-w-[28rem] break-words">{describe(i)}</td><td className="text-ui-ink2">{of(i)}</td><td className="text-sm text-ui-ink2">{when(i) || (typeof i.window === "string" ? capital(i.window) : "")}</td></tr>
                ))}
              </Table>
              {rows.length > many && <div className="border-t border-ui-line px-5 py-4"><button type="button" onClick={() => setMany(many + 100)} className="btn-secondary text-sm">Show more ({rows.length - many} left)</button></div>}
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
