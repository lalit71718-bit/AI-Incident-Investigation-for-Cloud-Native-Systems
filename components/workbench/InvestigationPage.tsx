"use client";

import { utc } from "@/lib/workbenchView";
import { ObservedFacts, RootCauses, WhoSaysWhat } from "../RootCauses";
import { Cite } from "../SavedEvidence";
import { CHECK_LABEL, SopPanel } from "../SopPanel";
import { WhatChanged } from "../WhatChanged";
import { methodOf, useWorkbench } from "./state";
import { Card, Empty, Go, Pill } from "./ui";

/** The steps of a running investigation, as they arrive. */
function Running() {
  const { liveSteps } = useWorkbench();
  return (
    <Card title="AEGIS is investigating" note="Steps appear as they complete.">
      <ol className="space-y-3 text-[15px]" aria-live="polite">
        {liveSteps.map((s, i) => <li key={i} className="flex gap-3"><span aria-hidden="true" className="font-bold text-ui-good">✓</span><span className="min-w-0"><b>{s.name}</b><span className="block text-ui-ink2">{s.detail}</span></span></li>)}
        <li className="flex gap-3"><span aria-hidden="true" className="mt-1.5 h-2.5 w-2.5 shrink-0 animate-pulse rounded-full bg-ui-brand" />Working…</li>
      </ol>
    </Card>
  );
}

/** The answer in one look: the cause, how sure the rules are, how it was found, and what to do with it. */
function Answer() {
  const { result, hyp, gate, old, correction, finalService, incident, latency, linkTo } = useAnswer();
  const byPerson = !!correction && gate !== "rejected", decided = gate !== "no-diagnosis" && gate !== "rejected";
  const none = !hyp && !byPerson;
  const label = none ? "Answer" : byPerson ? "Cause, entered by a person" : decided ? "Cause, confirmed by a person" : gate === "rejected" ? "Suspected cause, rejected by a person" : "Suspected cause, not confirmed yet";
  return (
    <section aria-label="The answer in short" className="rounded-xl bg-ui-inv p-6 text-ui-oninv md:p-8">
      <div className="grid items-end gap-x-10 gap-y-6 lg:grid-cols-[minmax(0,1fr)_auto]">
        <div className="min-w-0">
          <p className="text-[15px] text-ui-oninv2">{label}</p>
          <h2 className="font-display mt-1 break-words text-[2rem] leading-[1.1] md:text-[2.5rem]">{none ? result.outcome === "no-fault" ? "No fault was found in this data" : "No cause is named" : finalService}</h2>
          <p className="mt-2 max-w-[70ch] text-[17px] leading-relaxed">{none ? result.outcomeReason : byPerson ? correction!.cause : hyp!.title}</p>
          <p className="mt-3 text-[15px] leading-relaxed text-ui-oninv2">{!none && !byPerson && <>Confidence {hyp!.confidence}. </>}{methodOf(result)}{latency && ` It took ${latency}.`}</p>
        </div>
        {!old && <Go to={linkTo(decided && incident?.scope ? "remediation" : "approval")} look="btn-primary">{decided ? incident?.scope ? "Go to the repair" : "Open the approval" : "Review this cause"}</Go>}
      </div>
    </section>
  );
}
function useAnswer() {
  const w = useWorkbench(), ms = w.result!.latencyMs;
  return { ...w, result: w.result!, latency: ms ? (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`) : "" };
}

export function InvestigationPage() {
  const { incident, result, loading, opening, saved, shot, old, analysis, gate, sinceRun, hyp, picked, setPicked, locked, reviewLabel, loadRuns, sel, run, can, geminiConfigured } = useWorkbench();
  const stored = !!incident!.scope;
  const privacy = stored ? "This investigation uses fixed rules and sends nothing to an AI model. The AI agent has its own page."
    : geminiConfigured ? "Running sends this incident's redacted alerts and telemetry to Google Gemini on a free tier, where inputs may be used by Google to improve its products." : "";
  return (
    <div id="investigation" className="grid gap-4">
      {loading && <Running />}
      {!loading && saved && !shot && <p role="alert" className="panel px-5 py-4 text-[15px] font-semibold">{saved.snapshot ? "The checksum of the saved evidence is wrong, so this result is not shown. Run the investigation again." : "This investigation has no saved evidence."}</p>}
      {!loading && old && (
        <div role="status" className="rounded-xl border border-ui-line2 px-5 py-4 text-[15px] leading-relaxed">
          <b>You are looking at an earlier investigation</b> of {utc(saved!.run.at)}. Decisions are made about the newest one only.{" "}
          <button type="button" onClick={() => loadRuns(sel)} className="font-semibold underline">Show the newest</button>
          {saved!.run.decisions.length > 0 && <ul className="mt-2 list-disc pl-5">{saved!.run.decisions.map((d) => <li key={d.at}>{d.detail} <span className="text-ui-ink2">{d.actor}, {utc(d.at)}</span></li>)}</ul>}
        </div>
      )}
      {!result && !loading && !saved && (opening ? <Empty title="Loading the newest investigation…" /> : (
        <Empty title="Nobody has investigated this incident yet" action={can("investigate") && <button type="button" onClick={run} className="btn-primary text-sm">Find the cause</button>}>
          AEGIS compares the time of the incident with the time before, finds what was unusual, follows the failed requests from service to service, and names the service where they start.{privacy && <span className="mt-3 block text-sm">{privacy}</span>}
        </Empty>
      ))}
      {result && !loading && <>
        <Answer />
        {result.note && !analysis && <p role="note" className="rounded-xl bg-ui-well px-5 py-3.5 text-[15px] leading-relaxed">{result.note}</p>}
        {analysis && <ObservedFacts a={analysis} />}
        {shot && <WhatChanged releases={shot.releases ?? []} start={shot.scope.windows.incident.start} />}
        {(result.hypotheses.length > 1 || (!analysis && hyp)) && (
          <Card title={result.hypotheses.length > 1 ? "Hypotheses" : "The hypothesis"} note={result.hypotheses.length > 1 ? "Select one to read it and to decide about it." : undefined}>
            <div className={`grid gap-3 ${result.hypotheses.length > 1 ? "md:grid-cols-3" : ""}`}>
              {result.hypotheses.map((h, i) => (
                <button key={i} type="button" onClick={() => setPicked(i)} disabled={!old && locked && picked !== i} aria-pressed={picked === i}
                  className={`rounded-xl border p-4 text-left transition-colors disabled:opacity-50 ${picked === i ? "border-ui-ink bg-ui-field shadow-[inset_0_0_0_1px_var(--color-text-primary)]" : "border-ui-line hover:border-ui-line2"}`}>
                  <span className="text-sm text-ui-ink2">{i + 1}. {result.mode === "telemetry" ? "Confidence" : "Self-rated"} {h.confidence}</span>
                  <span className="mt-1.5 block text-[15px] font-semibold leading-snug">{h.title}</span>
                  <span className="mt-3 flex flex-wrap gap-1.5"><Pill>{h.status === "confirmed-by-verifier" ? "Citations verified" : h.status === "hypothesis" ? "Partly cited" : "Unsupported"}</Pill>{h.check && <Pill tone={h.check.verdict === "fits" ? "good" : "quiet"}>{CHECK_LABEL[h.check.verdict]}</Pill>}</span>
                  <span className="mt-2 block text-sm text-ui-ink2">{reviewLabel(i)}</span>
                </button>
              ))}
            </div>
            {hyp && !analysis && <p className="mt-5 max-w-[80ch] text-[15px] leading-relaxed">{hyp.rationale}</p>}
            {!!hyp?.figures?.length && <p role="note" className="mt-3 rounded-lg bg-ui-well px-4 py-3 text-[15px] leading-relaxed"><b>Check the numbers:</b> {hyp.figures.join(" ")}</p>}
            {hyp?.check && <p className="mt-3 text-[15px] leading-relaxed"><b>Check:</b> {hyp.check.reason}</p>}
            <p className="mt-4 text-sm leading-relaxed text-ui-ink2">&ldquo;Citations verified&rdquo; means each cited item exists and belongs to that service, not that the diagnosis or every number in the text is right. Confidence is the {result.mode.startsWith("gemini") ? "model" : "rule set"}&apos;s own rating and is not calibrated.</p>
          </Card>
        )}
        {analysis && <RootCauses a={analysis} focus={hyp?.service} />}
        {analysis && <WhoSaysWhat a={analysis} gate={old ? "no-diagnosis" : gate} since={old ? null : sinceRun} />}
        {result.sop && result.sop.length > 0 && <SopPanel steps={result.sop} reconsidered={result.reconsidered} />}
        <Card aria-label="How AEGIS worked">
          <details><summary className="w-fit cursor-pointer text-[17px] font-semibold">How AEGIS worked, step by step ({result.steps.length})</summary>
            <ol className="mt-4 space-y-3 text-[15px] leading-relaxed">{result.steps.map((s, i) => <li key={i} className="grid gap-x-6 border-t border-ui-line pt-3 md:grid-cols-[13rem_minmax(0,1fr)]"><b>{i + 1}. {s.name}</b><span className="min-w-0 break-words">{s.detail} <Cite ids={(s as { evidence?: string[] }).evidence ?? []} /></span></li>)}</ol>
          </details>
          <ul className="mt-4 flex flex-wrap gap-1.5" aria-label="About this run">
            <li><Pill>{result.mode === "gemini" ? `Gemini, ${result.model}` : result.mode === "gemini-adk" ? `Gemini with ADK agent, ${result.model}` : result.mode === "no-data" ? "No data, not investigated" : result.mode === "telemetry" ? "Fixed rules, no AI model" : "Offline rules, no AI model"}</Pill></li>
            {!shot && <><li><Pill>{result.redactions} values redacted</Pill></li><li><Pill>About {result.tokensApprox} tokens in</Pill></li></>}
            {result.toolCalls !== undefined && <li><Pill>{result.toolCalls} tool calls</Pill></li>}
            {!!result.retries && <li><Pill>{result.retries} retries</Pill></li>}
            {result.failed && <li><Pill tone="bad">Model call failed</Pill></li>}
            {result.context && <li><Pill>Sent {result.context.itemsSent} of {result.context.itemsIn} items</Pill></li>}
            {saved && shot && <li><Pill>{utc(saved.run.at)}</Pill></li>}
          </ul>
          {privacy && <p className="mt-3 text-sm text-ui-ink2">{privacy}</p>}
        </Card>
      </>}
    </div>
  );
}
