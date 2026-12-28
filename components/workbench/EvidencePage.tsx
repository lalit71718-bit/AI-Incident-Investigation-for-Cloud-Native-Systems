"use client";

import { behind } from "@/lib/workbenchView";
import { EvidencePanel } from "../EvidencePanel";
import { SavedEvidence } from "../SavedEvidence";
import { useWorkbench } from "./state";
import { Empty } from "./ui";

/** Where the lines come from. An incident that a website check opened is not text that a person typed in. */
const FROM = (i: { id: string; source: string }) => i.id.startsWith("live-") ? "From the check that opens your website every minute." : i.source === "submitted" ? "Text that a person typed in." : i.source === "collected" ? "From a recorded test." : "A made-up example.";

export function EvidencePage() {
  const { incident, saved, hyp, analysis, result, sel, picked, opening, loading } = useWorkbench();
  return (
    <div id="evidence">
      {incident!.scope ? saved ? <SavedEvidence key={`${saved.run.id}-${hyp?.service}`} saved={saved} cited={analysis && hyp ? behind(analysis, hyp.service) : []} about={hyp?.service ?? null} />
        : <Empty title={opening || loading ? "Loading the proof…" : "No proof yet"}>{!opening && !loading && "First press “Find the cause”. AEGIS then saves everything that it used, with a checksum."}</Empty>
        : result?.telemetry.length ? <EvidencePanel key={`${sel}-${picked}`} items={result.telemetry} citations={hyp?.evidence ?? []} from={FROM(incident!)} />
          : <Empty title={opening || loading ? "Loading the proof…" : result ? "This incident has no data" : "No proof yet"}>{!opening && !loading && !result && "First press “Find the cause”."}</Empty>}
    </div>
  );
}
