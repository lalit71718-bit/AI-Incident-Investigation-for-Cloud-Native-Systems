"use client";

import { useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import { evidenceSize, type EvidenceUse } from "@/lib/telemetryView";

/** How much room the saved evidence of the company uses. The numbers and the warning come from the server. Loads again when `tick` changes. */
export function EvidenceStorage({ api, tick, onlyWarning }: { api: ReturnType<typeof makeApi>; tick: number | string; onlyWarning?: boolean }) {
  const [use, setUse] = useState<EvidenceUse | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let current = true;
    api.get("/api/telemetry/snapshots").then((d) => { if (current) { setUse(d); setFailed(false); } }, () => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [api, tick]);
  if (failed) return <p role="status" className="text-xs">The storage used by saved evidence could not be loaded.</p>;
  if (!use || (onlyWarning && !use.message)) return null;
  return (
    <section aria-label="Storage for saved evidence" className="text-xs">
      {use.message && <p role={use.level === "notice" ? "status" : "alert"} className="panel mb-2 border-ui-focus px-4 py-3 text-sm font-semibold">{use.level === "notice" ? "Notice: " : "Warning: "}{use.message} Earlier evidence is never deleted.</p>}
      <p className="text-ui-ink2">Saved evidence: {evidenceSize(use.usedBytes)} of {evidenceSize(use.allowedBytes)} used ({use.usedPercent}%), {use.snapshots.toLocaleString("en")} investigation(s). {use.roomForRuns ? `Room for at least ${use.roomForRuns.toLocaleString("en")} more.` : "No room for another one."}</p>
    </section>
  );
}
