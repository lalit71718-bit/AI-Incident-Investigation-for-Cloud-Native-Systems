"use client";

import { useState } from "react";
import { EVENTS, GROUPS, IMPACT, offset, utc, utcDay, utcTime, type Analysis, type Group } from "@/lib/workbenchView";
import { Cite } from "./SavedEvidence";

const muted = "text-[rgba(5,5,5,0.68)]";
const FROM = { telemetry: "time from the telemetry", incident: "as reported", AEGIS: "time of AEGIS" };

/** What happened when. Only times that the records carry; everything else is said below the list. */
export function IncidentTimeline({ a, start }: { a: Analysis; start: string }) {
  const t = a.timeline;
  const [group, setGroup] = useState<Group | "">("");
  const of = (kind: string) => EVENTS[kind] ?? [kind, "signals"];
  const rows = t.events.filter((e) => !group || of(e.kind)[1] === group);
  return (
    <>
      <h2 className="panel-header font-display text-xl">What happened when</h2>
      <p className={`mt-1 text-xs ${muted}`}>All times are UTC, {utcDay(start)}. The second time counts from the start of the incident.</p>
      <div className="mt-3 rounded-2xl border border-[rgba(5,5,5,0.15)] p-3 text-sm">
        <b>{t.recovery.status === "recovered" ? "✓ It works again: " : t.recovery.status === "not shown" ? "✕ We cannot see that it works again: " : ""}</b>{t.recovery.text} <Cite ids={t.recovery.evidence} />
        {t.recovery.services.length > 0 && <details className="mt-1 text-xs"><summary className="cursor-pointer font-semibold">Per service</summary><ul className="mt-2 space-y-1.5">{t.recovery.services.map((s) => <li key={s.service}><b>{s.service}:</b> {s.text} <Cite ids={s.evidence} /></li>)}</ul><p className={`mt-2 ${muted}`}>Rule: {t.recovery.rule}</p></details>}
      </div>
      <div role="group" aria-label="Show only" className="mt-4 flex flex-wrap gap-1.5">
        {([["", "All"], ...GROUPS] as [Group | "", string][]).map(([k, label]) => {
          const n = k ? t.events.filter((e) => of(e.kind)[1] === k).length : t.events.length;
          return n > 0 && <button key={k} type="button" aria-pressed={group === k} onClick={() => setGroup(k)} className={`rounded-full border px-3 py-1.5 text-xs font-bold ${group === k ? "border-[#050505] bg-[#050505] text-[#ece8dc]" : "border-[rgba(5,5,5,0.15)] hover:bg-[rgba(224,72,196,0.14)]"}`}>{label} ({n})</button>;
        })}
      </div>
      <ol className="mt-4 border-l-2 border-[rgba(5,5,5,0.15)]">
        {rows.map((e, i) => {
          const [label, g] = of(e.kind);
          const key = e.kind === "first-signal" || g === "recovery" || e.kind === "incident";
          return (
            <li key={i} className="relative grid gap-x-4 gap-y-1 py-2.5 pl-5 text-sm sm:grid-cols-[8.5rem_7.5rem_minmax(0,1fr)]">
              <span aria-hidden="true" className={`absolute -left-[7px] top-4 h-3 w-3 rounded-full border-2 border-[#050505] ${key ? "bg-[#e048c4]" : "bg-[#f7f5ee]"}`} />
              <span className="font-mono-ui text-xs leading-5"><time dateTime={e.at} title={utc(e.at)} className="font-semibold">{utcDay(e.at) !== utcDay(start) && `${utcDay(e.at).slice(5)} `}{utcTime(e.at)}</time><span className={`block ${muted}`}>{offset(e.at, start)}</span></span>
              <span><span className={`badge ${key ? "" : "!bg-transparent !border-[rgba(5,5,5,0.35)]"} !tracking-normal`}>{label}</span></span>
              <span className="min-w-0 break-words">{e.service && <b>{e.service}: </b>}{e.text} <Cite ids={e.evidence} />
                <span className={`block text-xs ${muted}`}>{FROM[e.timeFrom]}{e.withinSeconds > 0 && `, exact to ${e.withinSeconds} s`}{e.beforeTheIncident && ", before the incident"}</span></span>
            </li>
          );
        })}
      </ol>
      {t.leftOut > 0 && <p className={`mt-2 text-xs ${muted}`}>{t.leftOut} more event(s) are not shown.</p>}
      {t.undated.length > 0 && <div className="mt-4 text-sm"><h3 className="font-bold">Time not known</h3><ul className="mt-1 list-disc space-y-1 pl-5">{t.undated.map((u) => <li key={u.service + u.signal}><b>{u.service}:</b> {u.text} <Cite ids={u.evidence} /></li>)}</ul></div>}
      {t.notKnown.length > 0 && <div role="note" className="mt-4 rounded-2xl border border-dashed border-[rgba(5,5,5,0.5)] p-3 text-sm"><h3 className="font-bold">What the data cannot show</h3><ul className="mt-1 list-disc space-y-1 pl-5">{t.notKnown.map((x) => <li key={x.service + x.signal}><b>{x.service}</b> sent no {x.signal} after {utcTime(x.lastRecord)} UTC. Not known: {x.cannotBeEstablished.join("; ")}. <Cite ids={x.evidence} /></li>)}</ul></div>}
    </>
  );
}

/** The impact as text, for everybody who cannot or does not want to use the drawing. */
export function ImpactList({ a }: { a: Analysis }) {
  const groups = Object.entries(IMPACT).sort((x, y) => x[1].order - y[1].order).map(([k, v]) => ({ ...v, rows: a.impact.filter((i) => i.label === k) })).filter((g) => g.rows.length);
  return (
    <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="impact">
      {groups.map((g) => (
        <section key={g.label} aria-label={g.label} className={`rounded-2xl border p-4 text-sm ${g.tone === "cause" ? "border-[#050505]" : g.tone === "possible" || g.tone === "unknown" || g.tone === "separate" ? "border-dashed border-[rgba(5,5,5,0.5)]" : "border-[rgba(5,5,5,0.15)]"}`}>
          <h3 className="text-xs font-bold tracking-widest">{g.label.toUpperCase()} ({g.rows.length})</h3>
          <ul className="mt-2 space-y-2">{g.rows.map((i) => <li key={i.service} className="break-words"><b>{i.service}</b> {i.text} <Cite ids={i.evidence} /></li>)}</ul>
        </section>
      ))}
    </div>
  );
}
