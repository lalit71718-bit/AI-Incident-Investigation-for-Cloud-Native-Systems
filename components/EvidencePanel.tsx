"use client";

import { useEffect, useRef, useState } from "react";
import { filterItems, NO_FILTER, type EvidenceFilter, type ViewItem } from "@/lib/evidence";

export type Citation = { id: string; service?: string; verified: boolean; reason?: string; item?: ViewItem };

const field =
  "rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-1.5 text-xs outline-none focus:ring-2 focus:ring-[#e048c4]";

/** Telemetry viewer with filters, plus drill-down from a citation (or any line) to the full redacted record. */
export function EvidencePanel({ items, citations, sourceLabel }: { items: ViewItem[]; citations: Citation[]; sourceLabel: string }) {
  const [filter, setFilter] = useState<EvidenceFilter>(NO_FILTER);
  const [open, setOpen] = useState<string | null>(null);
  const openRow = useRef<HTMLLIElement>(null);
  const cited = new Set(citations.filter((c) => c.verified).map((c) => c.id));
  const shown = filterItems(items, filter, cited);
  const services = [...new Set(items.map((i) => i.service))].sort();
  const kinds = [...new Set(items.map((i) => i.kind))].sort();
  const openItem = items.find((i) => i.id === open);

  useEffect(() => {
    openRow.current?.scrollIntoView({ block: "nearest" });
  }, [open]);

  function drill(id: string) {
    setFilter(NO_FILTER); // the cited line must never be hidden by an earlier filter
    setOpen(id);
  }

  return (
    <>
      {citations.length > 0 && (
        <ul aria-label="Evidence cited by the selected hypothesis" className="mb-3 space-y-1.5 text-xs">
          {citations.map((c, i) => (
            <li key={i} className="panel flex flex-wrap items-center gap-2 px-3 py-2">
              <span className={`badge ${c.verified ? "" : "badge-ink"}`}>{c.verified ? "VERIFIED" : "FLAGGED"}</span>
              <span className="font-mono-ui">{c.id}</span>
              <span className="text-[rgba(5,5,5,0.68)]">{c.verified ? `${c.item?.kind} on ${c.service}` : c.reason}</span>
              {items.some((t) => t.id === c.id) && (
                <button type="button" onClick={() => drill(c.id)} className="ml-auto font-semibold underline">
                  Show record<span className="sr-only"> {c.id}</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {items.length > 0 && (
        <div role="group" aria-label="Filter telemetry" className="mb-3 flex flex-wrap items-center gap-2 text-xs">
          <select aria-label="Signal type" value={filter.kind} onChange={(e) => setFilter({ ...filter, kind: e.target.value })} className={field}>
            <option value="">All signal types</option>
            {kinds.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
          <select aria-label="Service" value={filter.service} onChange={(e) => setFilter({ ...filter, service: e.target.value })} className={field}>
            <option value="">All services</option>
            {services.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <input type="search" aria-label="Search telemetry" placeholder="Search text" value={filter.query} onChange={(e) => setFilter({ ...filter, query: e.target.value })} className={field} />
          <label className="flex items-center gap-1.5 font-semibold">
            <input type="checkbox" checked={filter.citedOnly} onChange={(e) => setFilter({ ...filter, citedOnly: e.target.checked })} /> Cited only
          </label>
          <span role="status" className="text-[rgba(5,5,5,0.68)]">{shown.length} of {items.length} items</span>
        </div>
      )}

      <div className="telemetry-viewer p-5 text-[13px] leading-relaxed">
        <p className="text-[11px] tracking-[0.2em] opacity-70">
          TELEMETRY · {sourceLabel} · SECRETS REDACTED{items.length ? "" : " · run an investigation to load"}
        </p>
        <ul tabIndex={0} aria-label="Telemetry lines" className="mt-3 max-h-[28rem] space-y-1 overflow-auto">
          {shown.map((t) => (
            <li key={t.id} ref={t.id === open ? openRow : undefined}>
              <button
                type="button"
                onClick={() => setOpen(t.id === open ? null : t.id)}
                aria-expanded={t.id === open}
                className={`w-full rounded px-2 py-0.5 text-left ${cited.has(t.id) ? "hl bg-[rgba(224,72,196,0.14)]" : ""} ${t.id === open ? "outline outline-1 outline-[#e048c4]" : ""}`}
              >
                <span className="opacity-70">{t.ts}</span> <span className="opacity-80">[{t.kind}:{t.id}]</span> {t.service} · {t.text}
                {t.value !== undefined && <> = {t.value}</>}
                {cited.has(t.id) && <span className="ml-2 text-[10px] tracking-widest">◀ CITED</span>}
              </button>
            </li>
          ))}
        </ul>
        {items.length > 0 && shown.length === 0 && <p className="mt-2 opacity-80">No telemetry matches these filters.</p>}
      </div>

      {openItem && (
        <dl aria-label="Selected telemetry record" className="panel font-mono-ui mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 px-4 py-3 text-xs">
          <dt className="font-bold">id</dt><dd>{openItem.id}</dd>
          <dt className="font-bold">type</dt><dd>{openItem.kind}</dd>
          <dt className="font-bold">service</dt><dd>{openItem.service}</dd>
          <dt className="font-bold">time</dt><dd>{openItem.ts}</dd>
          <dt className="font-bold">text</dt><dd className="break-words">{openItem.text}</dd>
          {openItem.value !== undefined && (<><dt className="font-bold">value</dt><dd>{openItem.value}</dd></>)}
          <dt className="font-bold">cited</dt><dd>{cited.has(openItem.id) ? "yes, by the selected hypothesis" : "not cited by the selected hypothesis"}</dd>
        </dl>
      )}
    </>
  );
}
