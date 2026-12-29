// The pages of the workbench, in the order in which a person works on an incident. The sidebar, the "next" link and the quick search all read this list.
export type PageId = "incident" | "service-map" | "timeline" | "investigation" | "evidence" | "ai-agent" | "approval" | "remediation" | "related" | "audit-log" | "evaluation";
export type WorkbenchPage = { id: PageId; label: string; text: string; phase: string; telemetryOnly?: boolean; offMenu?: boolean };

export const PAGES: WorkbenchPage[] = [
  { id: "incident", label: "Incident", phase: "Understand", text: "What was reported, when it began and which data AEGIS received. Nothing here is a judgement about the cause." },
  { id: "service-map", label: "Service map", phase: "Understand", text: "All parts of your platform and how they are doing now. Below it: how far the failure of the chosen incident travelled." },
  { id: "timeline", label: "Timeline", phase: "Understand", text: "What happened when, from the first sign to the recovery.", telemetryOnly: true },
  { id: "investigation", label: "Investigation", phase: "Find the cause", text: "What AEGIS saw, which service it suspects, and why yes or why not." },
  { id: "evidence", label: "Proof", phase: "Find the cause", text: "The saved data behind every sentence of the investigation." },
  { id: "ai-agent", label: "AI agent", phase: "Find the cause", text: "An AI reads the records of this incident and tells you what broke, how sure it is, and what to do next.", telemetryOnly: true },
  { id: "approval", label: "Your decision", phase: "Decide and repair", text: "AEGIS only suggests. A person decides if this is the cause." },
  { id: "remediation", label: "Repair", phase: "Decide and repair", text: "From the suggestion to the check that it works again. Nothing runs without a yes from a person.", telemetryOnly: true },
  { id: "related", label: "Similar incidents", phase: "Learn", text: "Has something like this happened before? AEGIS suggests, a person decides.", telemetryOnly: true },
  { id: "audit-log", label: "Audit log", phase: "Learn", text: "Who did what, and when. The server writes this list, and nobody can change it here." },
  { id: "evaluation", label: "Accuracy test", phase: "Learn", text: "How often AEGIS finds the right cause, compared with an AI model that gets the raw logs.", offMenu: true },
];
/** The accuracy test is about AEGIS, not about an incident: the dashboard links to it. */
export const MENU = PAGES.filter((p) => !p.offMenu);
export const PHASES = [...new Set(PAGES.map((p) => p.phase))];
export const hrefOf = (id: PageId) => (id === "incident" ? "/workbench" : `/workbench/${id}`);
export const pageOf = (path: string): WorkbenchPage => PAGES.find((p) => hrefOf(p.id) === path.replace(/\/$/, "")) ?? PAGES[0];
