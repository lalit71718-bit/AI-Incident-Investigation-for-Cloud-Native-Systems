"use client";

import { IncidentTimeline } from "../IncidentTimeline";
import { useWorkbench } from "./state";
import { Empty } from "./ui";

export function TimelinePage() {
  const { analysis, shot, saved, opening, loading } = useWorkbench();
  return <div id="timeline">{analysis && shot ? <IncidentTimeline key={saved!.run.id} a={analysis} start={shot.scope.windows.incident.start} />
    : <Empty title={opening || loading ? "Loading the timeline…" : "No timeline yet"}>{!opening && !loading && (saved ? "The saved evidence of this investigation cannot be shown." : "Available after an investigation.")}</Empty>}</div>;
}
