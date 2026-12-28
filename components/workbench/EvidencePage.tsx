"use client";

import { behind } from "@/lib/workbenchView";
import { EvidencePanel } from "../EvidencePanel";
import { SavedEvidence } from "../SavedEvidence";
import { useWorkbench } from "./state";
import { Empty } from "./ui";

export function EvidencePage() {
  const { incident, saved, hyp, analysis, result, sel, picked, opening, loading } = useWorkbench();
  return (
    <div id="evidence">
      {incident!.scope ? saved ? <SavedEvidence key={`${saved.run.id}-${hyp?.service}`} saved={saved} cited={analysis && hyp ? behind(analysis, hyp.service) : []} about={hyp?.service ?? null} />
        : <Empty title={opening || loading ? "Loading the evidence…" : "No evidence yet"}>{!opening && !loading && "Available after an investigation. AEGIS then saves everything that it used, with a checksum."}</Empty>
        : <EvidencePanel key={result ? `${sel}-${picked}` : sel} items={result?.telemetry ?? []} citations={hyp?.evidence ?? []} sourceLabel={incident!.source === "collected" ? "Collected run" : incident!.source === "submitted" ? "User-submitted" : "Synthetic fixture"} />}
    </div>
  );
}
