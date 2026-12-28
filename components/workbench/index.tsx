"use client";

import { AiAgent } from "../AiAgent";
import { RelatedIncidents } from "../RelatedIncidents";
import { Remediation } from "../Remediation";
import { ApprovalPage } from "./ApprovalPage";
import { AuditPage } from "./AuditPage";
import { EvaluationPage } from "./EvaluationPage";
import { EvidencePage } from "./EvidencePage";
import { IncidentPage } from "./IncidentPage";
import { InvestigationPage } from "./InvestigationPage";
import { MapPage } from "./MapPage";
import type { PageId } from "./pages";
import { useWorkbench } from "./state";
import { TimelinePage } from "./TimelinePage";
import { Empty } from "./ui";

function AgentPage() {
  const { backend, incident, api, runs, can } = useWorkbench();
  if (!backend || incident!.source !== "submitted") return <Empty title="The AI agent works with incidents of your company">Choose one with data from the app.</Empty>;
  if (!runs) return <div id="ai-agent"><Empty title="Loading…" /></div>; // not yet known whether somebody investigated
  return <AiAgent key={incident!.id} api={api} id={incident!.id} newest={runs?.[0]?.id ?? ""} canAsk={can("investigate")} />;
}

function RemediationPage() {
  const { backend, api, sel, org, user, can, runs, gate, refreshAudit } = useWorkbench();
  if (!backend) return <Empty title="The repair page needs the AEGIS server" />;
  return <div id="remediation"><Remediation key={sel} api={api} incidentId={sel} orgId={org?.id} me={user?.email ?? null} role={org?.roleLabel} can={can} tick={`${runs?.[0]?.id ?? ""}-${gate}`} onChanged={() => refreshAudit(sel)} /></div>;
}

function RelatedPage() {
  const { api, incident, incidents, sel, can, org, runs, refreshAudit, loading, select } = useWorkbench();
  const here = incident!, others = incidents.filter((i) => i.scope && i.id !== sel && i.scope.environment === here.scope!.environment && i.scope.source === here.scope!.source);
  return <div id="related"><RelatedIncidents key={sel} api={api} incident={here} others={others} canDecide={can("diagnosis:review")} role={org?.roleLabel} tick={runs?.[0]?.id ?? ""} onDecided={() => refreshAudit(sel)} onOpen={(id) => { if (loading) return; select(id); document.getElementById("main")?.focus(); window.scrollTo({ top: 0 }); }} /></div>;
}

const VIEW: Record<PageId, React.ComponentType> = {
  incident: IncidentPage, "service-map": MapPage, timeline: TimelinePage, investigation: InvestigationPage, evidence: EvidencePage, "ai-agent": AgentPage,
  approval: ApprovalPage, remediation: RemediationPage, related: RelatedPage, "audit-log": AuditPage, evaluation: EvaluationPage,
};
export const WorkbenchView = ({ page }: { page: PageId }) => { const View = VIEW[page]; return <View />; };
