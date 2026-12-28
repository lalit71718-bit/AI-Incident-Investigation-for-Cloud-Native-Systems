"use client";

import { useState } from "react";
import { availability, limits, OUTCOME, utc, utcDay, utcTime, type Coverage } from "@/lib/workbenchView";
import { CodeChanges } from "../CodeChanges";
import { EvidenceStorage } from "../EvidenceStorage";
import { IntakeForm } from "../IntakeForm";
import { Cite } from "../SavedEvidence";
import { PageTop } from "./Frame";
import type { Incident } from "./incident";
import type { PageId } from "./pages";
import { useWorkbench } from "./state";
import { capital, Card, Empty, Fact, Go, short, Table } from "./ui";

const SIGNALS = [["logs", "Logs"], ["metrics", "Metrics"], ["traces", "Traces"]] as const;
const KIND: Record<string, string> = { live: "Live data", synthetic: "Synthetic data", historical: "Historical test data" };

/** What a person can do next with this incident, only from its state. */
function useNext(): { text: string; to: PageId; label: string } {
  const { result, gate, can, old, hyp, incident } = useWorkbench();
  if (!result) return can("investigate") ? { text: "Nobody has looked for the cause yet. Press \"Run Investigation\" at the top of the page.", to: "investigation", label: "Open the investigation" } : { text: "Somebody who may investigate has to start it.", to: "investigation", label: "Open the investigation" };
  if (old) return { text: "You are reading an earlier investigation. Decisions belong to the newest one.", to: "investigation", label: "Open the investigation" };
  if (gate === "no-diagnosis") return can("diagnosis:review") ? { text: hyp ? "AEGIS suspects a cause. Read the evidence, then confirm, correct or reject it." : "No cause was named. If you know it, you can enter it yourself.", to: "investigation", label: "Read the investigation" } : { text: "A person with the right role has to review the cause.", to: "investigation", label: "Read the investigation" };
  if (gate === "rejected") return { text: "The cause was rejected. Enter the right one, or investigate again.", to: "approval", label: "Enter the cause" };
  if (incident?.scope) return { text: "The cause is settled. Choose a repair, or follow the one already requested.", to: "remediation", label: "Go to remediation" };
  return { text: gate === "approved" ? "The dry run was approved. Nothing was executed." : gate === "blocked" ? "The action was blocked." : "Decide about the dry run.", to: "approval", label: "Open the approval" };
}

function Received({ c }: { c?: Coverage }) {
  if (!c || (c.status === "missing" && !c.usuallySent)) return <span className="text-ui-ink2">– Never sent</span>;
  return <span className="flex flex-wrap items-center gap-x-2 gap-y-1">{c.status === "present" ? <span><span aria-hidden="true" className="mr-1.5 text-ui-good">✓</span>{c.records.toLocaleString("en")}</span> : <b className="text-ui-bad">✕ {c.status === "missing" ? "Missing" : "Expired"}</b>}<Cite ids={[c.id]} label="Evidence" /></span>;
}

/** Only the incident itself: what was reported, when, for whom, and which data there is about it. */
export function IncidentPage() {
  const { api, org, can, linkTo, incident, incidents, backend, runs, saved, result, status, loading, opening, loadRuns, takeIt, error, sel, select, loadIncidentList, listed } = useWorkbench();
  const [form, setForm] = useState(false);
  const [all, setAll] = useState(false);
  const next = useNext();
  // The company's own incidents first. The samples stay out of the way until somebody asks for them.
  const mine = incidents.filter((i) => i.source === "submitted"), samples = incidents.filter((i) => i.source !== "submitted");
  const shown = all || !mine.length ? [...mine, ...samples] : [...mine, ...samples.filter((i) => i.id === sel)], hidden = incidents.length - shown.length;
  const s = saved?.snapshot?.content ?? null, back = s?.result.analysis.timeline.recovery;
  const own = incident?.source === "submitted";
  return (
    <div id="incidents">
      <PageTop>{can("incidents:submit") && <button type="button" onClick={() => setForm((o) => !o)} aria-expanded={form} className="btn-secondary text-sm">{form ? "Hide alert form" : "Submit your own alert"}</button>}</PageTop>
      <div className="grid gap-4">
        {form && <Card title="A new incident" note="AEGIS saves it for your company. After that you can run the investigation."><IntakeForm key={String(backend)} api={api} stored={backend} onSaved={async (id) => { await loadIncidentList(); select(id); }} /></Card>}
        {!incident ? !error && <Empty title={listed ? "No incident yet" : "Loading the incidents…"}>{listed && "AEGIS opens one when an alert arrives. You can also report one yourself with the button above."}</Empty> : (
          <div id="overview" className="grid gap-4">
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_19rem]">
              <Card aria-label="What was reported">
                <h2 className="font-display text-[1.75rem] leading-tight">{short(incident.title)}</h2>
                <ul className="mt-4 space-y-2" aria-label="Alerts">
                  {incident.alerts.map((a) => { const at = a.indexOf(": "); return <li key={a} className="flex gap-3 rounded-lg bg-[var(--color-error-muted)] px-4 py-3 text-[15px] leading-relaxed text-[var(--color-on-error-muted)]"><span aria-hidden="true" className="font-bold">!</span><span className="min-w-0">{at > 0 ? <><b>{a.slice(0, at)}</b>: {a.slice(at + 2)}</> : a}</span></li>; })}
                </ul>
                <dl className="mt-6 grid grid-cols-1 gap-x-6 gap-y-5 sm:grid-cols-2 xl:grid-cols-3">
                  <Fact name="Company">{own ? org?.name ?? "Local workspace" : "Built-in sample"}</Fact>
                  <Fact name="Environment">{incident.scope?.environment ?? "Not recorded"}</Fact>
                  <Fact name="Severity, as reported">{incident.severity ? capital(incident.severity) : "Not reported"}</Fact>
                  <Fact name="Status">{status}</Fact>
                  <Fact name="Began">{incident.scope ? utc(incident.scope.start) : incident.window}</Fact>
                  {incident.scope && <Fact name="Ended">{incident.scope.end ? utc(incident.scope.end) : "Still going on"}</Fact>}
                  <Fact name="Recovery">{!back ? "Not known" : back.status === "recovered" ? `Shown by the data at ${utc(back.at)}` : back.status === "nothing to recover from" ? "Nothing to recover from" : "Not shown by the data"} {back && <Cite ids={back.evidence} label="Evidence of the recovery" />}</Fact>
                </dl>
                {incident.scope && incident.scope.source !== "live" && <p role="note" className="mt-5 text-sm text-ui-ink2"><b>{KIND[incident.scope.source]}.</b> It was made for demonstration and tests. It is not live infrastructure.</p>}
              </Card>
              <div className="grid content-start gap-4">
                <Card title="Next step"><p className="text-[15px] leading-relaxed">{next.text}</p><div className="mt-4"><Go to={linkTo(next.to)} look="btn-primary">{next.label}</Go></div></Card>
                {own && backend && (
                  <Card title="Who works on it">
                    {incident.ack ? <p className="break-words text-[15px] leading-relaxed"><b>{incident.ack.by}</b><span className="block text-sm text-ui-ink2">since {utc(incident.ack.at)}</span></p>
                      : <><p className="text-[15px] text-ui-ink2">Nobody has taken it yet.</p>{can("investigate") && <button type="button" onClick={takeIt} className="btn-secondary mt-3 text-sm">I&apos;m on it</button>}</>}
                  </Card>
                )}
              </div>
            </div>

            <Card title="Telemetry of this incident" note="How many records each service sent while the incident was going on. Missing data is said, never filled in." flush>
              {s ? (
                <Table label="Telemetry per service" head={["Service", ...SIGNALS.map(([, l]) => l)]} min="34rem">
                  {availability(s).map((r) => <tr key={r.service}><th scope="row">{r.service}</th>{SIGNALS.map(([k]) => <td key={k}><Received c={r.signals[k]} /></td>)}</tr>)}
                </Table>
              ) : <p className="px-5 py-5 text-[15px] text-ui-ink2 md:px-6">{incident.scope ? "Known after the first investigation." : result ? `${result.telemetry.length} pasted line(s). This incident has no stored telemetry.` : "This incident has pasted text, not stored telemetry. Its lines appear after an investigation."}</p>}
            </Card>

            {backend && own && <CodeChanges key={incident.id} api={api} id={incident.id} tick={runs?.[0]?.id ?? ""} />}

            {(s || runs) && <div className={`grid items-start gap-4 ${s && runs ? "lg:grid-cols-2" : ""}`}>
              {s && <Card title="What to know about this data"><ul className="space-y-3 text-[15px] leading-relaxed" aria-label="Limits of the data">{limits(s, saved?.lateRecords ?? null).map((l) => { const at = l.text.indexOf(": "); return <li key={l.text} className="border-t border-ui-line pt-3 first:border-0 first:pt-0">{at > 0 && at < 24 ? <><b>{l.text.slice(0, at)}:</b>{l.text.slice(at + 1)}</> : l.text} <Cite ids={l.items} /></li>; })}</ul></Card>}
              {runs && (
                <Card title={`Investigation history (${runs.length}${runs.length === 100 ? ", the newest" : ""})`} note={runs.length > 1 ? "Select one to read it on all pages." : undefined}>
                  {!runs.length ? <p className="text-[15px] text-ui-ink2">Nobody has investigated this incident yet.</p> : (
                    <ul className="max-h-80 space-y-2 overflow-y-auto">
                      {runs.map((r, i) => {
                        const text = <><span className="block text-[15px] font-semibold">{utcDay(r.at)}, {utcTime(r.at)} UTC{i === 0 && " (newest)"}</span><span className="block text-sm text-ui-ink2">{r.mode === "telemetry" ? "Fixed rules" : r.mode === "offline-heuristic" ? "Offline rules" : capital(r.mode)}, {r.failed ? "model failed" : r.outcome ? OUTCOME[r.outcome] ?? r.outcome : `${r.diagnoses} hypothesis(es)`}</span></>;
                        return <li key={r.id}>{r.snapshotSha256 ? <button type="button" disabled={loading || opening} aria-pressed={saved?.run.id === r.id} onClick={() => loadRuns(sel, r.id)} className={`w-full rounded-lg border px-4 py-2.5 text-left disabled:opacity-60 ${saved?.run.id === r.id ? "border-ui-ink bg-ui-well" : "border-ui-line hover:border-ui-line2 hover:bg-ui-hover"}`}>{text}</button> : <span className="block px-4 py-2.5">{text}</span>}</li>;
                      })}
                    </ul>
                  )}
                  {incident.scope && <div className="mt-4 border-t border-ui-line pt-4"><EvidenceStorage api={api} tick={`${sel}-${runs?.[0]?.id ?? ""}-${error}`} /></div>}
                </Card>
              )}
            </div>}
          </div>
        )}

        {incidents.length > 0 && (
          <Card title="All incidents" note="Select one to see it on every page." flush>
            <Table label="All incidents" head={["Incident", "Severity", "Kind", "Began", "In work"]} min="46rem">
              {shown.map((i: Incident) => (
                <tr key={i.id} className={i.id === sel ? "bg-ui-well" : "hover:bg-ui-hover"}>
                  <th scope="row"><button type="button" disabled={loading} aria-pressed={i.id === sel} onClick={() => { select(i.id); window.scrollTo({ top: 0 }); }} className="text-left underline-offset-4 hover:underline">{short(i.title)}</button></th>
                  <td>{i.severity ? <span className={i.severity === "critical" ? "font-semibold text-ui-bad" : ""}>{capital(i.severity)}</span> : <span className="text-ui-ink2">Not given</span>}</td>
                  <td>{i.scope ? "Stored telemetry" : i.source === "submitted" ? "Pasted text" : "Sample"}</td>
                  <td className="whitespace-nowrap text-ui-ink2">{i.scope ? `${utcDay(i.scope.start)}, ${utcTime(i.scope.start).slice(0, 5)} UTC` : i.createdAt ? `${utcDay(i.createdAt)}, ${utcTime(i.createdAt).slice(0, 5)} UTC` : "Not recorded"}</td>
                  <td className="max-w-[14rem] break-words text-ui-ink2">{i.ack?.by ?? "–"}</td>
                </tr>
              ))}
            </Table>
            {hidden > 0 && <div className="border-t border-ui-line px-5 py-4"><button type="button" onClick={() => setAll(true)} className="btn-secondary text-sm">Show {hidden} samples</button></div>}
          </Card>
        )}
      </div>
    </div>
  );
}
