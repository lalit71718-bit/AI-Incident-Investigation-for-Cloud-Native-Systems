"use client";

import Link from "next/link";
import { useState } from "react";
import { EVENTS, GROUPS, IMPACT, offset, utc, utcDay, utcTime, type Analysis, type Group } from "@/lib/workbenchView";
import { Cite } from "./SavedEvidence";
import { Card, Figures } from "./workbench/ui";

const muted = "text-ui-ink2";
const FROM = { telemetry: "Time from the telemetry", incident: "As reported", AEGIS: "Time of AEGIS" };

const lasts = (ms: number) => { const s = Math.round(ms / 1000); return s < 90 ? `${s} s` : s < 5400 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${(s / 3600).toFixed(1)} h`; };

/** What happened when. Only times that the records carry; everything else is said below the list. */
export function IncidentTimeline({ a, start }: { a: Analysis; start: string }) {
  const t = a.timeline;
  const [group, setGroup] = useState<Group | "">("");
  const of = (kind: string) => EVENTS[kind] ?? [kind, "signals"];
  const rows = t.events.filter((e) => !group || of(e.kind)[1] === group);
  const at = (kind: string) => t.events.find((e) => e.kind === kind)?.at;
  const first = at("first-signal"), made = at("created"), lost = t.events.filter((e) => e.kind === "failed-traces").at(-1)?.at;
  const back = t.recovery.status === "recovered";
  const figures = [
    ...(first ? [{ name: "First sign", value: `${utcTime(first)} UTC`, text: `${offset(first, start).slice(1)} ${first < start ? "before" : "after"} the reported start` }] : []),
    ...(made ? [{ name: "Incident opened", value: `${utcTime(made)} UTC`, text: first && made > first ? `${lasts(Date.parse(made) - Date.parse(first))} after the first sign` : undefined }] : []),
    ...(lost ? [{ name: "Last failed request", value: `${utcTime(lost)} UTC`, text: "in the stored traces" }] : []),
    { name: "Recovery", value: back ? "✓ Shown" : t.recovery.status === "not shown" ? "✕ Not shown" : "Nothing to show", text: back && t.recovery.at ? `at ${utcTime(t.recovery.at)} UTC` : "in the data of this investigation", tone: (back ? "good" : t.recovery.status === "not shown" ? "bad" : undefined) as "good" | "bad" | undefined },
  ];
  return (
    <div className="grid gap-4">
      {figures.length > 1 && <Figures rows={figures} />}
      <Card title={`${t.recovery.status === "recovered" ? "Recovered" : t.recovery.status === "not shown" ? "Recovery is not shown" : "Recovery"}`}>
        <p className="max-w-[80ch] text-[15px] leading-relaxed">{t.recovery.text} <Cite ids={t.recovery.evidence} /></p>
        {t.recovery.status === "not shown" && <p className={`mt-1.5 max-w-[80ch] text-[15px] leading-relaxed ${muted}`}>This timeline ends when the investigation read the data. A repair after that has its own recovery check, under <Link href="/workbench/remediation" className="font-semibold text-ui-ink underline">Remediation</Link>.</p>}
        {t.recovery.services.length > 0 && <details className="mt-3 text-[15px]"><summary className="w-fit cursor-pointer font-semibold">Per service</summary><ul className="mt-3 space-y-2 leading-relaxed">{t.recovery.services.map((s) => <li key={s.service}><b>{s.service}:</b> {s.text} <Cite ids={s.evidence} /></li>)}</ul><p className={`mt-3 text-sm ${muted}`}>Rule: {t.recovery.rule}</p></details>}
      </Card>
      <Card title="What happened, in order" note={`All times are UTC, ${utcDay(start)}. The distance is counted from the reported start.`}>
        <div role="group" aria-label="Show only" className="flex flex-wrap gap-2">
          {([["", "All"], ...GROUPS] as [Group | "", string][]).map(([k, label]) => {
            const n = k ? t.events.filter((e) => of(e.kind)[1] === k).length : t.events.length;
            return n > 0 && <button key={k} type="button" aria-pressed={group === k} onClick={() => setGroup(k)} className={`min-h-9 rounded-lg border px-3 text-sm font-semibold ${group === k ? "border-ui-ink bg-ui-inv text-ui-oninv" : "border-ui-line hover:bg-ui-hover"}`}>{label} ({n})</button>;
          })}
        </div>
        <ol className="mt-6 border-l-2 border-ui-line sm:ml-[7.5rem]">
          {rows.map((e, i) => {
            const [label, g] = of(e.kind);
            const key = e.kind === "first-signal" || g === "recovery" || e.kind === "incident" || e.kind === "created";
            return (
              <li key={i} className="relative pb-6 pl-6 last:pb-0">
                <span aria-hidden="true" className={`absolute -left-[8px] top-1 h-3.5 w-3.5 rounded-full border-2 ${key ? "border-ui-ink bg-ui-brand" : "border-ui-line2 bg-ui-panel"}`} />
                <span className="figure block sm:absolute sm:-left-[7.5rem] sm:top-0 sm:w-[6.25rem] sm:text-right"><time dateTime={e.at} title={utc(e.at)} className="text-[15px] font-semibold">{utcDay(e.at) !== utcDay(start) && `${utcDay(e.at).slice(5)} `}{utcTime(e.at)}</time><span className={`text-[13px] max-sm:ml-2 sm:block ${muted}`}>{offset(e.at, start).replace("+0 s", "0 s")}</span></span>
                <p className="text-[15px] font-semibold leading-snug max-sm:mt-1">{label}{e.service && <span className="font-normal"> in <b>{e.service}</b></span>}</p>
                <p className="mt-0.5 max-w-[78ch] break-words text-[15px] leading-relaxed">{e.text} <Cite ids={e.evidence} /></p>
                <p className={`text-[13px] ${muted}`}>{FROM[e.timeFrom]}{e.withinSeconds > 0 && `, exact to ${e.withinSeconds} s`}{e.beforeTheIncident && ", before the reported start"}</p>
              </li>
            );
          })}
        </ol>
        {t.leftOut > 0 && <p className={`mt-4 text-sm ${muted}`}>{t.leftOut} further event(s) are not shown.</p>}
      </Card>
      {t.undated.length > 0 && <Card title="Without a usable time"><ul className="list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed">{t.undated.map((u) => <li key={u.service + u.signal}><b>{u.service}:</b> {u.text} <Cite ids={u.evidence} /></li>)}</ul></Card>}
      {t.notKnown.length > 0 && <Card title="What the data cannot show"><ul className="list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed">{t.notKnown.map((x) => <li key={x.service + x.signal}><b>{x.service}</b> sent no {x.signal} after {utcTime(x.lastRecord)} UTC. Not known: {x.cannotBeEstablished.join("; ")}. <Cite ids={x.evidence} /></li>)}</ul></Card>}
    </div>
  );
}

const LOOK: Record<string, string> = { cause: "bg-ui-inv", direct: "bg-[var(--color-error)]", indirect: "bg-[var(--color-error)] opacity-60", possible: "bg-[var(--color-warning)]", separate: "bg-ui-ink2", ok: "bg-[var(--color-success)]", unknown: "bg-ui-ink2 opacity-50" };

/** The impact as text, for everybody who cannot or does not want to use the drawing. */
export function ImpactList({ a }: { a: Analysis }) {
  const groups = Object.entries(IMPACT).sort((x, y) => x[1].order - y[1].order).map(([k, v]) => ({ ...v, rows: a.impact.filter((i) => i.label === k) })).filter((g) => g.rows.length);
  return (
    <Card title="Who is affected" note="Every label comes from stored requests. A service without an observed fault can still have one that sent no data." data-testid="impact">
      <div className="grid gap-x-8 gap-y-6 [grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr))]">
        {groups.map((g) => (
          <section key={g.label} aria-label={g.label} className="min-w-0 border-t border-ui-line pt-3">
            <h3 className="flex items-center gap-2 text-[15px] font-semibold"><span aria-hidden="true" className={`h-2.5 w-2.5 rounded-full ${LOOK[g.tone]}`} />{g.label} ({g.rows.length})</h3>
            <ul className="mt-2 space-y-3 text-[15px] leading-relaxed">{g.rows.map((i) => <li key={i.service} className="break-words"><b className="block">{i.service}</b><span className="text-ui-ink2">{i.text}</span> <Cite ids={i.evidence} /></li>)}</ul>
          </section>
        ))}
      </div>
    </Card>
  );
}
