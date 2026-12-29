"use client";

import { Fragment, useState } from "react";
import { Select } from "@/components/app/Picker";
import { filterItems, NO_FILTER, type EvidenceFilter, type ViewItem } from "@/lib/evidence";
import { capital, Card, Pill } from "./workbench/ui";

export type Citation = { id: string; service?: string; verified: boolean; reason?: string; item?: ViewItem };

const KIND: Record<string, string> = { log: "Message", metric: "Number", span: "Step of a request", event: "Event" };
const kindOf = (k: string) => KIND[k] ?? capital(k);
const cell = "px-5 py-3 text-left align-top";

/** The data of an incident without stored telemetry: a website check, pasted text or an example. Every line opens; the lines behind the cause are marked. */
export function EvidencePanel({ items, citations, from }: { items: ViewItem[]; citations: Citation[]; from: string }) {
  const [filter, setFilter] = useState<EvidenceFilter>(NO_FILTER);
  const [open, setOpen] = useState<string | null>(null);
  const cited = new Set(citations.filter((c) => c.verified).map((c) => c.id)), wrong = citations.filter((c) => !c.verified);
  const shown = filterItems(items, filter, cited);
  const services = [...new Set(items.map((i) => i.service))].sort(), kinds = [...new Set(items.map((i) => i.kind))].sort();
  const some = cited.size > 0 && cited.size < items.length; // a filter that changes nothing is not shown
  const filters = services.length > 1 || kinds.length > 1 || some || items.length > 8;

  return (
    <div className="space-y-4">
      {wrong.length > 0 && (
        <div role="note" className="panel px-5 py-4 text-[15px]">
          <p className="font-semibold">! {wrong.length === 1 ? "One proof" : `${wrong.length} proofs`} could not be found in the data</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-ui-ink2">{wrong.map((c, i) => <li key={i} className="break-words"><span className="font-mono-ui text-[13px]">{c.id}</span>{c.reason && `: ${c.reason}`}</li>)}</ul>
        </div>
      )}
      <Card title="What AEGIS read" note={`${from} Known secrets are hidden. Click a line to see everything about it.`} flush>
        {filters && (
          <div role="group" aria-label="Filter the data" className="flex flex-wrap items-center gap-2 border-b border-ui-line px-5 py-3 text-sm">
            {kinds.length > 1 && <Select quiet label="Kind of data" value={filter.kind} onChange={(kind) => setFilter({ ...filter, kind })} options={[["", "All kinds of data"], ...kinds.map((k) => [k, kindOf(k)] as const)]} className="w-48 max-w-full" />}
            {services.length > 1 && <Select quiet label="Service" value={filter.service} onChange={(service) => setFilter({ ...filter, service })} options={[["", "All services"], ...services.map((s) => [s, s] as const)]} className="w-56 max-w-full" />}
            <input type="search" aria-label="Search the data" placeholder="Search" value={filter.query} onChange={(e) => setFilter({ ...filter, query: e.target.value })} className="h-10 w-48 max-w-full rounded-lg border border-ui-line bg-ui-field px-3 text-sm outline-none hover:border-ui-line2 focus:ring-2 focus:ring-ui-focus" />
            {some && <label className="flex min-h-10 cursor-pointer items-center gap-2 px-1 font-semibold"><input type="checkbox" checked={filter.citedOnly} onChange={(e) => setFilter({ ...filter, citedOnly: e.target.checked })} /> Only the proof</label>}
            <span role="status" className="ml-auto text-[13px] text-ui-ink2">{shown.length} of {items.length} lines</span>
          </div>
        )}
        {shown.length > 0 ? (
          <div className="max-h-[36rem] overflow-auto" tabIndex={0} role="group" aria-label="Data, scrolls sideways">
            <table className="w-full min-w-[40rem] text-[15px] leading-snug">
              <thead className="sticky top-0 bg-ui-well text-[13px] text-ui-ink2"><tr>{["Time", "What it says", "Service", "Proof"].map((h) => <th key={h} scope="col" className="px-5 py-2.5 text-left font-medium">{h}</th>)}</tr></thead>
              <tbody>
                {shown.map((t) => (
                  <Fragment key={t.id}>
                    <tr className={`cursor-pointer border-t border-ui-line hover:bg-ui-hover ${open === t.id ? "bg-ui-hover" : ""}`} onClick={() => setOpen(t.id === open ? null : t.id)}>
                      <td className={`${cell} figure whitespace-nowrap text-ui-ink2`}>{t.ts || "–"}</td>
                      <td className={`${cell} break-words`}><button type="button" aria-expanded={t.id === open} className="text-left font-semibold" onClick={(e) => { e.stopPropagation(); setOpen(t.id === open ? null : t.id); }}>{t.text}{t.value !== undefined && ` = ${t.value}`}</button></td>
                      <td className={`${cell} break-words text-ui-ink2`}>{t.service}</td>
                      <td className={`${cell} whitespace-nowrap`}>{cited.has(t.id) ? <Pill tone="good">Used</Pill> : <span className="text-ui-ink2">–</span>}</td>
                    </tr>
                    {open === t.id && (
                      <tr className="bg-ui-hover"><td colSpan={4} className="px-5 pb-4">
                        <dl aria-label="The selected line" className="flex flex-wrap gap-x-10 gap-y-2 text-sm">
                          {([["Kind", kindOf(t.kind)], ["Number of the line", t.id], ...(t.value !== undefined ? [["Value", String(t.value)]] : []), ["Proof", cited.has(t.id) ? "Yes, for the selected cause" : "Not for the selected cause"]]).map(([k, v]) => <div key={k}><dt className="text-[13px] text-ui-ink2">{k}</dt><dd className="font-semibold">{v}</dd></div>)}
                        </dl></td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="px-5 py-6 text-[15px] text-ui-ink2">Nothing fits these filters.</p>}
      </Card>
    </div>
  );
}
