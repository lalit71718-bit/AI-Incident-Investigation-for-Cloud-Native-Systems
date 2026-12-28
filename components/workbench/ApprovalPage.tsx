"use client";

import { useState } from "react";
import { utc } from "@/lib/workbenchView";
import { Cite } from "../SavedEvidence";
import { methodOf, useWorkbench } from "./state";
import { Card, Empty, Go, Pill, type Tone } from "./ui";

const field = "mt-1.5 w-full min-h-11 rounded-lg border border-ui-line2 bg-ui-field px-3 py-2 text-[15px] font-normal outline-none focus:ring-2 focus:ring-ui-focus";

function Choice({ title, text, children }: { title: string; text: string; children: React.ReactNode }) {
  return <li className="flex min-w-0 flex-col justify-between gap-4 border-t border-ui-line py-4 sm:flex-row sm:items-center"><span className="min-w-0"><b className="block text-[15px]">{title}</b><span className="text-[15px] leading-relaxed text-ui-ink2">{text}</span></span><span className="shrink-0">{children}</span></li>;
}

/** The decision of a person about the cause. The server checks the role and the newest investigation again. */
export function ApprovalPage() {
  const w = useWorkbench();
  const { incident, org, can, linkTo, result, hyp, observed, old, gate, sinceRun, review, correction, analysis, post, decisionErr, loadRuns, sel, finalService, recovery, recErr, checkRecovery, opening, loading } = w;
  const [correcting, setCorrecting] = useState(false);
  const [corr, setCorr] = useState({ service: "", cause: "" });
  const [afterText, setAfterText] = useState("");
  const scope = !!incident!.scope, open = gate === "no-diagnosis" || gate === "rejected", settled = !open;
  const reasons = analysis && hyp ? analysis.problems.flatMap((p) => p.candidates).find((c) => c.service === hyp.service)?.supports ?? [] : [];
  const state: [Tone, string] = gate === "no-diagnosis" ? hyp ? ["warn", "Not reviewed"] : ["quiet", "No diagnosis"] : gate === "rejected" ? ["bad", "Rejected"] : gate === "blocked" ? ["bad", "Blocked"] : ["good", gate === "confirmed" ? "Confirmed" : gate === "corrected" ? "Corrected" : "Approved"];
  // A fixed template, not advice derived from the evidence. The service name can come from a correction typed by a person,
  // so only plain service names are put into the command.
  const dryRunText = !finalService ? "" : /^[a-z0-9][a-z0-9._-]*$/i.test(finalService) ? `kubectl rollout restart deploy/${finalService} --dry-run=server` : "No command template: the service name is not a plain deployment name.";

  if (old) return (
    <div id="approvals"><Empty title="This is an earlier investigation" action={<button type="button" onClick={() => loadRuns(sel)} className="btn-primary text-sm">Show the newest</button>}>Decisions are made about the newest investigation.{decisionErr && <p role="alert" className="mt-3 font-semibold text-ui-ink">{decisionErr}</p>}</Empty></div>
  );
  if (!result) return (
    <div id="approvals"><Empty title={opening || loading ? "Loading…" : "Nothing to decide yet"} action={!opening && !loading && <Go to={linkTo("investigation")}>Open the investigation</Go>}>{!opening && !loading && "Available after an investigation."}{decisionErr && <p role="alert" className="mt-3 font-semibold text-ui-ink">{decisionErr}</p>}</Empty></div>
  );
  return (
    <div id="approvals" className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <div className="grid min-w-0 gap-4">
        <Card aria-label="The diagnosis">
          <div className="flex flex-wrap items-center justify-between gap-3"><p className="text-[15px] text-ui-ink2">Is this the cause?</p><Pill tone={state[0]}>{state[1]}</Pill></div>
          <h2 className="font-display mt-1 break-words text-[1.75rem] leading-tight">{settled && correction ? correction.service : hyp?.service ?? "No root cause was named"}</h2>
          <p className="mt-1.5 text-[17px] leading-relaxed">{settled && correction ? correction.cause : hyp?.title ?? "There is no diagnosis to confirm. If you know the cause, you can enter it yourself."}</p>
          {hyp && !(settled && correction) && <p className="mt-2 text-[15px] text-ui-ink2">Confidence {hyp.confidence}. {methodOf(result)}</p>}
          {open && reasons.length > 0 && <>
            <h3 className="mt-6 text-[15px] font-semibold">Why AEGIS suspects it</h3>
            <ul className="mt-2 space-y-2 text-[15px] leading-relaxed">{reasons.slice(0, 3).map((r) => <li key={r.text} className="flex gap-3"><span aria-hidden="true" className="text-ui-good">✓</span><span className="min-w-0">{r.text} <Cite ids={r.evidence} /></span></li>)}</ul>
          </>}
          {settled && review && <p className="mt-5 break-words rounded-lg bg-[var(--color-success-muted)] px-4 py-3 text-[15px] leading-relaxed text-[var(--color-on-success-muted)]"><b>{review.detail}</b><span className="block">{review.actor}, {utc(review.at)}</span></p>}
          {settled && scope && <div className="mt-5"><p className="mb-3 text-[15px] leading-relaxed">The cause is settled. The next step is the repair. It needs its own approval.</p><Go to={linkTo("remediation")} look="btn-primary">Go to Remediation</Go></div>}
          {!can("remediation:approve") && <p className="mt-5 rounded-lg bg-ui-well px-4 py-3 text-[15px]">Your role ({org?.roleLabel}) can read this, but not review the diagnosis or approve a fix.</p>}
        </Card>

        {can("diagnosis:review") && open && (
          <Card title="Your decision" note="It is written into the audit log with your name.">
            <ul>
              {hyp && <Choice title="The evidence convinces me" text="The cause counts as confirmed. After that a repair can be requested."><button type="button" onClick={() => post("confirm")} className="btn-primary text-sm">Confirm Diagnosis</button></Choice>}
              <Choice title={hyp ? "Another cause is right" : "I know the cause"} text="You write the service and the cause yourself."><button type="button" onClick={() => setCorrecting((c) => !c)} aria-expanded={correcting} className="btn-secondary text-sm">{hyp ? "Correct Diagnosis" : "Enter the cause yourself"}</button></Choice>
              {correcting && (
                <li><form className="grid gap-3 border-t border-ui-line py-4 text-sm font-medium sm:grid-cols-2" onSubmit={async (e) => { e.preventDefault(); if (await post("correct", { correction: corr })) setCorrecting(false); }}>
                  <label>Service<input required aria-label="Correct service" placeholder="cartservice" value={corr.service} onChange={(e) => setCorr({ ...corr, service: e.target.value })} className={field} /></label>
                  <label>Cause<input required aria-label="Correct cause" placeholder="It runs out of memory" value={corr.cause} onChange={(e) => setCorr({ ...corr, cause: e.target.value })} className={field} /></label>
                  <div className="sm:col-span-2"><button type="submit" className="btn-primary text-sm">Save correction</button></div>
                </form></li>
              )}
              {hyp && <Choice title="This is wrong" text="The cause is rejected. Nothing can be repaired with it."><button type="button" onClick={() => post("reject")} className="btn-secondary text-sm">Reject Hypothesis</button></Choice>}
            </ul>
          </Card>
        )}
        {decisionErr && <p role="alert" className="rounded-xl border border-ui-bad px-4 py-3 text-[15px] font-semibold">{decisionErr}</p>}

        {!scope && settled && (
          <Card title="Dry-run preview" note="A fixed command. It changes nothing.">
            <pre className="telemetry-viewer overflow-x-auto whitespace-pre-wrap p-4 text-[13px]">{dryRunText}</pre>
            {can("remediation:approve") && (gate === "confirmed" || gate === "corrected") && (
              <div className="mt-4 flex flex-wrap gap-2">
                <button type="button" onClick={() => post("approve")} className="btn-primary text-sm">Approve Dry-Run</button>
                <button type="button" onClick={() => post("block")} className="btn-secondary text-sm">Block Unsafe Action</button>
              </div>
            )}
            {gate === "approved" && <p className="mt-4 text-[15px] leading-relaxed">Approved as a dry run and recorded on the server. Nothing was executed: this workbench has no cluster credentials.</p>}
            {gate === "blocked" && <p className="mt-4 text-[15px] font-semibold">Blocked and recorded. No action taken.</p>}
          </Card>
        )}
        {!scope && can("remediation:approve") && gate === "approved" && (
          <Card title="Recovery check" note={<>After you apply the change yourself, paste telemetry from a later window for <b>{finalService}</b>. AEGIS compares error logs and latency with the earlier window.</>}>
            <textarea aria-label="Post-change telemetry" rows={3} value={afterText} onChange={(e) => setAfterText(e.target.value)} placeholder="10:20:00 [span] paymentservice: payment.Charge = 90" className={`${field} font-mono-ui !mt-0 text-sm`} />
            <button type="button" onClick={() => checkRecovery(afterText)} className="btn-primary mt-3 text-sm">Check recovery</button>
            {recErr && <p role="alert" className="mt-3 text-[15px] font-semibold">{recErr}</p>}
            {recovery && <p className="mt-3 text-[15px] leading-relaxed" role="status"><Pill>{recovery.verdict}</Pill> {recovery.reason} Before: {recovery.before.errorLogs} error logs, peak {recovery.before.maxLatencyMs ?? "n/a"} ms. After: {recovery.after.errorLogs} error logs, peak {recovery.after.maxLatencyMs ?? "n/a"} ms.</p>}
          </Card>
        )}
      </div>

      {observed.length > 0 && (
        <Card title="Observed faults" note="Acknowledging says that you have seen a fault. It confirms no root cause and unlocks no action.">
          <ul className="text-[15px]">
            {observed.slice(0, 50).map((o, i) => {
              const seen = sinceRun.some((e) => e.action === "acknowledge" && e.detail.startsWith(`Observed fault acknowledged: ${o.service} ${o.signal}: `));
              return (
                <li key={`${o.service}-${o.signal}`} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-ui-line py-3 first:border-0 first:pt-0">
                  <span className="min-w-0 flex-[1_1_12rem] break-words leading-snug"><b className="block">{o.service}</b><span className="text-ui-ink2">{o.text}</span></span>
                  {seen ? <Pill tone="good">Acknowledged</Pill> : can("diagnosis:review") && <button type="button" onClick={() => post("acknowledge", { observedIndex: i })} aria-label={`Acknowledge ${o.signal} of ${o.service}`} className="btn-secondary !min-h-9 !px-3 !py-1.5 text-sm">Acknowledge</button>}
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </div>
  );
}
