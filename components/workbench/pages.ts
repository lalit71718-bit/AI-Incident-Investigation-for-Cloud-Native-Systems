// The pages of the workbench, in the order in which a person works on an incident. The sidebar, the "next" link and the quick search all read this list.
export type PageId = "incident" | "service-map" | "timeline" | "investigation" | "evidence" | "ai-agent" | "approval" | "remediation" | "related" | "audit-log" | "evaluation";
export type WorkbenchPage = { id: PageId; label: string; text: string; phase: string; telemetryOnly?: boolean };

export const PAGES: WorkbenchPage[] = [
  { id: "incident", label: "Incident", phase: "Understand", text: "What was reported, when it began and which data AEGIS received. Nothing here is a judgement about the cause." },
  { id: "service-map", label: "Service map", phase: "Understand", text: "Which service calls which, and how far the failure travelled." },
  { id: "timeline", label: "Timeline", phase: "Understand", text: "What happened when, from the first sign to the recovery.", telemetryOnly: true },
  { id: "investigation", label: "Investigation", phase: "Find the cause", text: "What was measured, which cause AEGIS suspects, and what speaks for and against it." },
  { id: "evidence", label: "Evidence", phase: "Find the cause", text: "The saved records behind every sentence of the investigation." },
  { id: "ai-agent", label: "AI agent", phase: "Find the cause", text: "An AI reads the records of this incident and tells you what broke, how sure it is, and what to do next.", telemetryOnly: true },
  { id: "approval", label: "Approval", phase: "Decide and repair", text: "AEGIS only suspects. A person says whether the cause is right." },
  { id: "remediation", label: "Remediation", phase: "Decide and repair", text: "From the recommendation to the checked recovery. Nothing runs without an approval.", telemetryOnly: true },
  { id: "related", label: "Related incidents", phase: "Learn", text: "Has something like this happened before? AEGIS suggests, a person decides.", telemetryOnly: true },
  { id: "audit-log", label: "Audit log", phase: "Learn", text: "Who did what, and when. The server writes this list, and nobody can change it here." },
  { id: "evaluation", label: "Evaluation", phase: "Learn", text: "How often AEGIS finds the right cause, compared with an AI model that gets the raw logs." },
];
export const PHASES = [...new Set(PAGES.map((p) => p.phase))];
export const hrefOf = (id: PageId) => (id === "incident" ? "/workbench" : `/workbench/${id}`);
export const pageOf = (path: string): WorkbenchPage => PAGES.find((p) => hrefOf(p.id) === path.replace(/\/$/, "")) ?? PAGES[0];
