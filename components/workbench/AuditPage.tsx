"use client";

import { useState } from "react";
import { utcDay, utcTime } from "@/lib/workbenchView";
import { useWorkbench } from "./state";
import { capital, Card, Empty, Table } from "./ui";

const FIRST = 30;

export function AuditPage() {
  const { entries, sel, org, decisionErr } = useWorkbench();
  const [many, setMany] = useState(FIRST);
  const link = (format: string) => `/api/audit/export?incidentId=${encodeURIComponent(sel)}&format=${format}${org ? `&org=${org.id}` : ""}`;
  return (
    <div id="audit-log">
      {decisionErr && <p role="alert" className="mb-4 rounded-xl border border-ui-bad px-4 py-3 text-[15px] font-semibold">{decisionErr}</p>}
      {!entries.length ? <Empty title="Nothing recorded yet">Every investigation and every decision about this incident is stored on the server and listed here.</Empty> : (
        <Card title={`${entries.length} ${entries.length === 1 ? "entry" : "entries"}`} note="Newest first." flush
          action={<div className="flex flex-wrap gap-2"><a className="btn-secondary !min-h-10 !px-4 !py-2 text-sm" href={link("csv")}>Download CSV</a><a className="btn-secondary !min-h-10 !px-4 !py-2 text-sm" href={link("json")}>Download JSON</a></div>}>
          <Table label="Audit log" head={["Time (UTC)", "What", "Details", "Who"]} min="46rem">
            {[...entries].reverse().slice(0, many).map((a) => (
              <tr key={a.id}>
                <td className="figure whitespace-nowrap text-ui-ink2">{utcDay(a.at)}<br />{utcTime(a.at)}</td>
                <th scope="row" className="whitespace-nowrap" data-action={a.action}>{capital(a.action.replace(/[_-]/g, " "))}</th>
                <td className="w-[55%] leading-relaxed [overflow-wrap:anywhere]">{a.detail}</td>
                <td className="w-[22%] text-ui-ink2 [overflow-wrap:anywhere]">{a.actor}</td>
              </tr>
            ))}
          </Table>
          {entries.length > many && <div className="border-t border-ui-line px-5 py-4"><button type="button" onClick={() => setMany(many + 100)} className="btn-secondary text-sm">Show more ({entries.length - many} left)</button></div>}
        </Card>
      )}
    </div>
  );
}
