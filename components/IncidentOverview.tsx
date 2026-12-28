"use client";

import type { AuditEntry, GateState } from "@/lib/decisions";
import { availability, limits, OUTCOME, statusOf, utc, type RunInfo, type SavedRun, type Scope, type Severity } from "@/lib/workbenchView";
import { Cite } from "./SavedEvidence";
import { SourceBadge } from "./Telemetry";

const muted = "text-[rgba(5,5,5,0.68)]";
export type Incident = { id: string; title: string; window: string; alerts: string[]; source: "fixture" | "collected" | "submitted"; severity?: Severity | null; createdAt?: string; scope?: Scope; ack?: { by: string; at: string } | null };
const SIGNALS = [["logs", "Logs"], ["metrics", "Metrics"], ["traces", "Traces"]] as const;

function Fact({ name, children }: { name: string; children: React.ReactNode }) {
  return <div className="min-w-0"><dt className={`text-xs ${muted}`}>{name}</dt><dd className="mt-0.5 break-words text-sm font-semibold">{children}</dd></div>;
}

/** What is known about the incident itself, before any judgement about its cause. */
export function IncidentOverview({ incident, company, runs, saved, gate, entries, pasted, onRun, onIt, busy, changes }: {
  incident: Incident; company: string | null; runs: RunInfo[] | null; saved: SavedRun | null; gate: GateState; entries: AuditEntry[]; pasted: number | null; onRun: (id: string) => void; onIt?: () => void; busy: boolean; changes?: React.ReactNode;
}) {
  const s = saved?.snapshot?.content ?? null;
  const back = s?.result.analysis.timeline.recovery;
  const newest = runs?.[0];
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="panel-header font-display text-xl">Overview</h2>
        {incident.scope && <SourceBadge s={incident.scope.source} />}
      </div>
      <p className="mt-2 break-words text-base font-bold">{incident.title}</p>
      {incident.ack ? <p className="mt-2 break-words text-sm"><span className="badge mr-2">In work</span>{incident.ack.by} is on it since {utc(incident.ack.at)}.</p>
        : onIt && <p className="mt-2 text-sm"><button type="button" onClick={onIt} className="btn-primary !px-4 !py-2 text-xs">I&apos;m on it</button> <span className={`text-xs ${muted}`}>Shows your team that you work on this.</span></p>}
      {incident.scope && incident.scope.source !== "live" && <p role="note" className="mt-2 rounded-xl border border-dashed border-[rgba(5,5,5,0.5)] px-3 py-2 text-xs"><b>{incident.scope.source === "synthetic" ? "Synthetic data." : "Historical test data."}</b> It was made for demonstration and tests. It is not live infrastructure.</p>}
      <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 md:grid-cols-3">
        <Fact name="Company">{incident.source === "submitted" ? company ?? "Local workspace" : "Built-in sample"}</Fact>
        <Fact name="Environment">{incident.scope?.environment ?? "Not recorded"}</Fact>
        <Fact name="Severity (as reported)">{incident.severity ? incident.severity[0].toUpperCase() + incident.severity.slice(1) : "Not reported"}</Fact>
        <Fact name="Status">{statusOf(gate, newest, entries.some((e) => e.action === "investigation_run"))}</Fact>
        <Fact name="Time">{incident.scope ? <>{utc(incident.scope.start)}<br />to {incident.scope.end ? utc(incident.scope.end) : "now (still going on)"}</> : incident.window}</Fact>
        <Fact name="Recovery">{!back ? "Not known" : back.status === "recovered" ? `Shown by the data at ${utc(back.at)}` : back.status === "nothing to recover from" ? "Nothing to recover from" : "Not shown by the data"} {back && <Cite ids={back.evidence} label="Evidence of the recovery" />}</Fact>
      </dl>

      {changes}

      <h3 className="mt-5 text-sm font-bold">Telemetry in the incident window</h3>
      {s ? (
        <div className="mt-2 overflow-x-auto" tabIndex={0} role="group" aria-label="Telemetry per service, scrolls sideways">
          <table className="w-full min-w-[420px] text-left text-xs">
            <thead className={muted}><tr><th scope="col" className="py-1.5 pr-3">Service</th>{SIGNALS.map(([k, l]) => <th key={k} scope="col" className="pr-3">{l}</th>)}</tr></thead>
            <tbody className="divide-y divide-[rgba(5,5,5,0.09)]">{availability(s).map((r) => (
              <tr key={r.service}><th scope="row" className="py-1.5 pr-3">{r.service}</th>{SIGNALS.map(([k]) => { const c = r.signals[k]; return (
                <td key={k} className="pr-3">{!c || c.status === "missing" ? (c?.usuallySent ? <b>✕ Missing</b> : <span className={muted}>– never sent</span>) : c.status === "present" ? <>● {c.records.toLocaleString("en")}</> : <b>✕ Expired</b>} {c && <Cite ids={[c.id]} label="Evidence" />}</td>
              ); })}</tr>
            ))}</tbody>
          </table>
        </div>
      ) : <p className={`mt-1 text-sm ${muted}`}>{incident.scope ? "Known after the first investigation." : pasted === null ? "This incident has pasted text, not stored telemetry. Its lines appear after an investigation." : `${pasted} pasted line(s). This incident has no stored telemetry.`}</p>}
      {s && (
        <ul className="mt-3 list-disc space-y-1 pl-5 text-xs" aria-label="Limits of the data">
          {limits(s, saved?.lateRecords ?? null).map((l) => <li key={l.text}>{l.text} <Cite ids={l.items} /></li>)}
        </ul>
      )}

      {runs && (
        <>
          <h3 className="mt-5 text-sm font-bold">Investigation history ({runs.length}{runs.length === 100 ? ", the newest" : ""})</h3>
          {!runs.length ? <p className={`mt-1 text-sm ${muted}`}>Nobody has investigated this incident yet.</p> : (
            <ul className="mt-2 max-h-56 space-y-1 overflow-y-auto text-xs">
              {runs.map((r, i) => {
                const text = <><b>{utc(r.at)}</b> · {r.mode === "telemetry" ? "fixed rules" : r.mode === "offline-heuristic" ? "offline rules" : r.mode} · {r.failed ? "model failed" : r.outcome ? OUTCOME[r.outcome] ?? r.outcome : `${r.diagnoses} hypothesis(es)`}{i === 0 && " · newest"}</>;
                return <li key={r.id}>{r.snapshotSha256 ? <button type="button" disabled={busy} aria-pressed={saved?.run.id === r.id} onClick={() => onRun(r.id)} className={`w-full rounded-xl border px-3 py-2 text-left disabled:opacity-60 ${saved?.run.id === r.id ? "border-[#050505] bg-[rgba(224,72,196,0.14)]" : "border-[rgba(5,5,5,0.09)] hover:border-[#e048c4]"}`}>{text}</button> : <span className="block px-3 py-2">{text}</span>}</li>;
              })}
            </ul>
          )}
        </>
      )}
    </>
  );
}
