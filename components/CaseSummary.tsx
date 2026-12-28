"use client";

import type { ReactNode } from "react";
import type { GateState } from "@/lib/decisions";
import { utc, type Release } from "@/lib/workbenchView";
import type { Incident } from "./IncidentOverview";
import { Cite } from "./SavedEvidence";

type Found = { service?: string; title?: string; confidence?: string; method: string; outcome?: string; reason?: string; byPerson: boolean };

function Cell({ name, children, dark = false }: { name: string; children: ReactNode; dark?: boolean }) {
  return (
    <div className={`min-w-0 p-5 ${dark ? "rounded-[14px] bg-ui-inv  text-ui-oninv shadow-[inset_0_1px_0_rgba(255,255,255,0.22),0_12px_22px_-16px_rgba(20,8,20,0.9)]" : ""}`}>
      <dt className={`text-[13px] font-semibold ${dark ? "text-ui-oninv2" : "text-ui-ink2"}`}>{name}</dt>
      <dd className="mt-1.5 break-words">{children}</dd>
    </div>
  );
}

/** The case at a glance, only from what the page already knows: what was reported, what is suspected and how that was found, what changed, and what a person can do next. */
export function CaseSummary({ incident, gate, status, busy, old, can, onIt, found, proof, releases }: {
  incident: Incident; gate: GateState; status: string; busy: boolean; old: boolean; can: (permission: string) => boolean; onIt?: () => void; found: Found | null; proof: string[]; releases: Release[] | null;
}) {
  const decided = gate === "confirmed" || gate === "corrected" || gate === "approved" || gate === "blocked";
  const none = found && !found.title;
  const small = "mt-1.5 text-[13px] leading-relaxed", soft = "text-ui-ink2";
  const last = releases?.filter((r) => !r.takesBack).at(-1);
  const next: { text: string; to?: string; label?: string } = busy ? { text: "AEGIS is working. The result appears on this page." }
    : !found ? can("investigate") ? { text: "Nobody has looked for the cause yet.", to: "#incidents", label: "Go to Run Investigation" } : { text: "Somebody who may investigate has to start it." }
    : old ? { text: "You are reading an earlier investigation. Decisions belong to the newest one.", to: "#investigation", label: "Open the investigation" }
    : gate === "no-diagnosis" ? !can("diagnosis:review") ? { text: "A person with the right role has to review the cause.", to: "#investigation", label: "Read the evidence" } : { text: none ? "No cause was named. If you know it, you can enter it yourself." : "Read the evidence, then confirm, correct or reject the cause.", to: "#approvals", label: "Review the cause" }
    : gate === "rejected" ? { text: "The cause was rejected. Enter the right one, or investigate again.", to: "#approvals", label: "Enter the cause" }
    : incident.scope ? { text: "The cause is settled. Choose an action, or follow the one already requested. Every action needs its own approval.", to: "#remediation", label: "Go to remediation" }
    : { text: gate === "approved" ? "The dry run was approved. Nothing was executed." : gate === "blocked" ? "The action was blocked." : "Decide about the dry run.", to: "#approvals", label: "Open the approval gate" };

  return (
    <section aria-label="The case at a glance" data-testid="case" className="panel min-w-0 p-1.5 xl:col-span-3">
      <dl className="grid md:grid-cols-2 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)_minmax(0,1fr)_minmax(0,1.05fr)]">
        <Cell name="What was reported">
          <p className="font-display text-lg leading-snug">{incident.title.replace(/ \(\d+ alert.*\)$/, "")}</p>
          <p className={`${small} ${soft}`}>{incident.severity && <><b className="text-ui-bad">! {incident.severity[0].toUpperCase() + incident.severity.slice(1)}</b> as reported. </>}{status}.</p>
          {incident.ack ? <p className="mt-2 break-words text-[13px]"><b>In work:</b> {incident.ack.by}, since {utc(incident.ack.at)}.</p>
            : onIt && <><button type="button" onClick={onIt} className="btn-secondary mt-3 text-sm">I&apos;m on it</button><p className={`${small} ${soft}`}>Shows your team that you work on this.</p></>}
        </Cell>
        <Cell name={!found ? "Cause" : none ? "Cause" : decided ? found.byPerson ? "Cause, entered by a person" : "Cause, confirmed by a person" : gate === "rejected" ? "Cause, rejected by a person" : "Suspected cause, not confirmed"} dark={!!found?.title}>
          {!found ? <><p className="font-display text-lg leading-snug">Not known yet</p><p className={`${small} ${soft}`}>{busy ? "The investigation is running." : "It appears here after an investigation, with its evidence."}</p></>
            : none ? <><p className="font-display text-lg leading-snug">{found.outcome === "no-fault" ? "No fault found in this data" : "No cause named"}</p><p className={`${small} ${soft}`}>{found.reason ?? found.method}</p></>
            : <>
              <p className="font-display text-[1.65rem] leading-tight">{found.service}</p>
              <p className="mt-1 text-[15px] leading-snug">{found.title}{found.confidence && !found.byPerson && `. Confidence ${found.confidence}`}</p>
              <p className={`${small} text-ui-oninv2`}>{found.method}</p>
              {proof.length > 0 && <p className="mt-3 flex flex-wrap items-center gap-2 text-sm font-bold"><span>View evidence</span><Cite ids={proof.slice(0, 3)} label="First evidence of the suspected cause" /></p>}
            </>}
        </Cell>
        <Cell name="What changed before">
          {last ? <><p className="font-display text-lg leading-snug">{last.service} {last.version}</p><p className={`${small} ${soft}`}>{last.title}. The pipeline reported this version. A change beside a failure is a hint, not a proof.</p><p className="mt-2"><Cite ids={[last.id]} label="The release" /></p></>
            : <><p className="font-display text-lg leading-snug">{releases ? "No new version" : "Not known"}</p><p className={`${small} ${soft}`}>{releases ? "The pipeline reported no new version in this time." : "Shown for incidents with stored telemetry, after an investigation."}</p></>}
        </Cell>
        <Cell name="Next step">
          <p className="text-[15px] font-semibold leading-snug">{next.text}</p>
          {next.to && <a href={next.to} className="btn-secondary mt-3 text-sm">{next.label}</a>}
        </Cell>
      </dl>
    </section>
  );
}
