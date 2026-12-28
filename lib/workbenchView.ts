// Types and small pure helpers of the Workbench for investigations of stored telemetry. Nothing is calculated about the incident here:
// every number, label and reason comes from the saved snapshot. These helpers only choose words and order.
import type { GateState } from "./decisions";
import type { ServiceMapData } from "../components/ServiceMap";

export type Severity = "critical" | "high" | "medium" | "low";
export type Scope = { start: string; end: string | null; environment: string; source: "live" | "synthetic" | "historical" };
export type RunInfo = { id: string; at: string; mode: string; failed: boolean; latencyMs: number; diagnoses: number; outcome: string | null; engine: string | null; snapshotBytes: number | null; snapshotSha256: string | null };

export type Reason = { text: string; evidence: string[]; part?: string; points?: number };
export type Observed = { service: string; signal: string; level: string; text: string; data: string; began: string | null; evidence: string[] };
export type Candidate = { service: string; points: number; parts: Record<string, number>; supports: Reason[]; opposes: Reason[]; couldNotBeJudged: Reason[]; note: string; evidence: string[] };
export type Cause = { service: string; failure: string; title: string; confidence: "low" | "medium" | "high"; confidenceReasons: string[]; open: string | null; evidence: string[] };
export type Missing = { condition: string; text: string; wouldHelp: string; evidence: string[] };
export type Problem = { problem: number; requests: number; failedRequests: number; slowRequests: number; connectedByTraces: boolean; answer: string; causes: Cause[]; missing: Missing[]; candidates: Candidate[]; moreCandidates: number };
export type Impact = { service: string; label: string; cause: string | null; requests: number; path: string[]; traces: string[]; text: string; evidence: string[] };
export type Dependency = { caller: string; target: string; calls: number; failed: number; callsEarlier: number; failedEarlier: number; withoutDataOfTheTarget: number; evidence: string[] };
export type TimelineEvent = { at: string; kind: string; service: string | null; text: string; withinSeconds: number; timeFrom: "telemetry" | "incident" | "AEGIS"; beforeTheIncident: boolean; evidence: string[] };
export type Recovery = { status: string; text: string; rule: string; at: string | null; evidence: string[]; services: { service: string; status: string; text: string; evidence: string[] }[] };
export type Timeline = { events: TimelineEvent[]; leftOut: number; undated: { service: string; signal: string; text: string; evidence: string[] }[]; recovery: Recovery; notKnown: { service: string; signal: string; lastRecord: string; cannotBeEstablished: string[]; evidence: string[] }[] };
export type Analysis = { answer: string; reason: string; observed: Observed[]; problems: Problem[]; missing: Missing[]; services: { service: string; status: string; requests: number; evidence: string[] }[]; dependencies: Dependency[]; moreProblems: number; impact: Impact[]; timeline: Timeline; evidence: string[] };
export type Item = { id: string } & Record<string, unknown>;
export type Coverage = Item & { service: string; signal: string; window: string; status: string; records: number; last: string | null; arrivalTimeUsed: number; usuallySent: boolean };
/** What the pipeline of the company said about a new version. AEGIS did not measure it. */
export type Release = Item & { service: string; window: string; at: string; version: string; previousVersion: string; commit: string | null; previousCommit: string | null; title: string; files: string; diff: string; takesBack: boolean };
export type Snapshot = {
  scope: { environment: string; source: Scope["source"]; readAt: string; windows: Record<"earlier" | "lead" | "incident", { start: string; end: string }>; openEnd: boolean; preliminary: boolean; records: number };
  engine: string; scoringSha256: string; settingsSha256: string; formulas: Record<string, string>; leftOut: Record<string, number>;
  services: string[]; coverage: Coverage[]; gaps: Item[]; traces: (Item & { window: string; stored: number; failed: number; incomplete: number })[]; noLongerStored: string[]; shortened: { what: string; used: number; available: number }[];
  requestCoverage: { text: string; share: number | null }; unknownMetrics: string[];
  releases?: Release[]; // absent in investigations of earlier versions
  result: { outcome: "diagnosis" | "no-fault" | "insufficient"; outcomeReason: string; steps: { name: string; detail: string }[]; hypotheses: { service: string; title: string }[]; analysis: Analysis };
};
export type SavedRun = {
  run: RunInfo & { model?: string | null; steps?: { name: string; detail: string }[]; hypotheses?: unknown[]; note: string | null; decisions: { at: string; action: string; detail: string; actor: string }[] };
  snapshot: { engine: string; readAt: string; savedAt: string; bytes: number; sha256: string; checksumOk: boolean; content: Snapshot | null } | null;
  lateRecords: number | null;
  opinions?: Opinion[]; // newest first
  gemini?: { available: boolean; model: string; mostPerRun: number }; // both absent while the API is still an earlier version
  telemetry?: unknown[] | null; // the lines of a reported incident, which has no snapshot
};

// ---------- second opinion of Gemini ----------

export type OpinionCause = { service: string; known: boolean; failure: string; confidence: "low" | "medium" | "high"; explanation: string; evidence: string[]; invented: string[]; figures: string[]; status: "supported" | "partly" | "unsupported" };
export type Opinion = {
  id: string; at: string; by: string; state: "answered" | "unusable" | "failed"; model: string; servedModel: string | null; tokensIn: number | null; tokensOut: number | null; tokensThinking: number | null; latencyMs: number; requests: number; retries: number;
  sent: { items: number; available: number; characters: number }; error: string | null;
  opinion: { answer: string; causes: OpinionCause[]; summary: string; evidence: string[]; invented: string[]; figures: string[]; doubts: { text: string; evidence: string[]; invented: string[]; figures: string[] }[]; nextCheck: string } | null;
  agreement: { result: string; text: string; rules: { answer: string; causes: [service: string, failure: string][] } } | null;
};
/** The words of opinion.compare() in the backend. */
export const AGREEMENT: Record<string, { label: string; good: boolean }> = {
  same: { label: "✓ SAME ANSWER AS THE RULES", good: true }, "same-service": { label: "SAME SERVICE, OTHER FAILURE", good: true }, partly: { label: "PARTLY THE SAME", good: false }, different: { label: "≠ DIFFERENT FROM THE RULES", good: false },
  "only-gemini": { label: "ONLY GEMINI NAMES A CAUSE", good: false }, "only-rules": { label: "GEMINI NAMES NO CAUSE", good: false }, "no-cause": { label: "NEITHER NAMES A CAUSE", good: false }, unsupported: { label: "✕ EVIDENCE DOES NOT HOLD", good: false },
};
export const OPINION_CHECK: Record<OpinionCause["status"], string> = { supported: "✓ CITED EVIDENCE EXISTS", partly: "! PARTLY SUPPORTED", unsupported: "✕ NO REAL EVIDENCE" };
export const FAILURE: Record<string, string> = { errors: "answers with errors", slow: "is slow", "not reachable": "is not reachable", cpu: "needs too much CPU", memory: "runs out of memory", other: "has another kind of fault" };

// ---------- evidence items ----------

export const TABLES: [table: string, letter: string, label: string][] = [
  ["evidence", "R", "Original records"], ["evidence", "T", "Traces"], ["logPatterns", "L", "Error lines"], ["requests", "Q", "Requests"], ["steps", "S", "Requests per service, from traces"], ["readings", "M", "Metrics"], ["releases", "V", "Releases"],
  ["tracePatterns", "P", "Failed and slow requests"], ["traceChains", "W", "Paths of a failure"], ["calls", "D", "Calls"], ["coverage", "B", "Received telemetry"], ["gaps", "G", "Gaps"], ["traces", "N", "Trace counts"], ["points", "C", "Points"], ["about", "I", "Incident"],
];
export const kindOf = (id: string) => TABLES.find(([, letter]) => letter === id[0])?.[2] ?? "Evidence";

/** Every saved item by its id. */
export function itemsOf(s: Snapshot): Map<string, Item> {
  const all = s as unknown as Record<string, unknown>;
  const lists = [...new Set(TABLES.map(([t]) => t))].map((t) => (Array.isArray(all[t]) ? (all[t] as Item[]) : []));
  return new Map(lists.flat().filter((i) => typeof i?.id === "string").map((i) => [i.id, i]));
}

const n = (v: unknown) => (typeof v === "number" ? (Number.isInteger(v) ? v.toLocaleString("en") : String(+v.toPrecision(3))) : "?");
const list = (v: unknown) => (Array.isArray(v) ? v.join(" > ") : "");
const pct = (v: unknown) => (typeof v === "number" ? `${Math.round(v * 100)}%` : "?");

/** One line about an item, only from its own fields. */
export function describe(i: Item): string {
  switch (i.id[0]) {
    case "R": return i.kind === "log" ? `${i.severity ?? "log"}: ${i.text ?? ""}` : i.kind === "span" ? `${i.name ?? "span"}, ${n(i.durationMs)} ms${i.status === "error" ? ", error" : ""}${i.code ? `, code ${i.code}` : ""}` : `${i.name ?? "metric"} = ${n(i.value)}`;
    case "T": return `Trace ${i.traceId}`;
    case "L": return `${n(i.count)} × "${i.pattern}"`;
    case "Q": return `${n(i.requests)} requests, ${n(i.serverErrors)} server errors${i.p95Ms == null ? "" : `, 95% faster than ${n(i.p95Ms)} ms`}`;
    case "S": return `${n(i.total)} requests in traces, ${n(i.failed)} failed, ${n(i.slow)} slow${i.p95Ms == null ? "" : `, 95% faster than ${n(i.p95Ms)} ms`}`;
    case "M": return `${i.metric}: median ${n(i.median)}, lowest ${n(i.lowest)}, highest ${n(i.highest)}`;
    case "P": return `${n(i.requests)} ${i.failed ? "failed" : "slow"} requests${list(i.failed ? i.origins : i.slowBy) && ` that start in ${list(i.failed ? i.origins : i.slowBy)}`}`;
    case "W": return `${n(i.requests)} requests: ${list(i.path)}`;
    case "D": return `${i.caller} calls ${i.target}: ${n(i.calls)} calls, ${n(i.failed)} failed`;
    case "B": return `${i.signal}: ${n(i.records)} records, ${i.status}`;
    case "G": return `${i.metric}: ${n(i.missingReadings)} readings missing`;
    case "N": return "requestsStored" in i ? `requests of all services together: ${n(i.requestsStored)} in the stored traces, ${n(i.requestsCounted)} counted` : `${n(i.stored)} traces, ${n(i.failed)} failed, ${n(i.incomplete)} incomplete`;
    case "C": return `${i.service}: ${n(i.points)} points, ${pct(i.originFailed)} of the failed requests start here`;
    case "V": return `Version ${i.version || "not known"} of ${i.service} went live${i.previousVersion ? `, before it was ${i.previousVersion}` : ""}${i.title ? `: ${i.title}` : ""}`;
    case "I": return `Incident ${i.incidentId}, ${n(i.records)} records read`;
    default: return "";
  }
}

/** Ids of stored telemetry records behind an item, and trace ids. They are only a few examples of all. */
export function originals(i: Item): { records: number[]; traces: string[] } {
  const ref = i.ref as { examples?: number[] } | undefined;
  const records = [...(typeof i.recordId === "number" ? [i.recordId] : []), ...(ref?.examples ?? [])];
  const examples = "PWD".includes(i.id[0]) && Array.isArray(i.examples) ? (i.examples as string[]) : [];
  return { records: [...new Set(records)], traces: [...new Set([...(typeof i.traceId === "string" ? [i.traceId] : []), ...examples])] };
}

// ---------- times ----------

/** The same moment written in UTC. The server sends its database's time zone, for example "+05:30"; a time without a zone counts as UTC. */
function inUtc(iso: string): string {
  const d = new Date(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? iso : d.toISOString();
}
export const utcDay = (iso: string) => inUtc(iso).slice(0, 10);
export const utcTime = (iso: string) => inUtc(iso).slice(11, 19);
export const utc = (iso: string | null) => (iso ? `${utcDay(iso)} ${utcTime(iso)} UTC` : "not known");

/** Distance from the reported start, for example "+2 min 05 s". */
export function offset(at: string, start: string): string {
  const s = Math.round((Date.parse(at) - Date.parse(start)) / 1000);
  const a = Math.abs(s), h = Math.floor(a / 3600), m = Math.floor((a % 3600) / 60);
  return `${s < 0 ? "−" : "+"}${h ? `${h} h ${String(m).padStart(2, "0")} min` : m ? `${m} min ${String(a % 60).padStart(2, "0")} s` : `${a} s`}`;
}

// ---------- words ----------

/** Where the incident stands. It is put together from the newest run and the decisions; AEGIS never closes an incident by itself. */
export function statusOf(gate: GateState, newest: RunInfo | undefined, investigated: boolean): string {
  if (gate === "confirmed") return "Cause confirmed by a person";
  if (gate === "corrected") return "Cause entered by a person";
  if (gate === "approved") return "Cause confirmed, dry run approved";
  if (gate === "blocked") return "Cause confirmed, action blocked";
  if (gate === "rejected") return "Diagnosis rejected by a person";
  if (!newest) return investigated ? "Investigated, waiting for a person" : "Not investigated yet";
  if (newest.outcome === "no-fault") return "Investigated: no fault found in the data";
  if (newest.outcome === "insufficient" || !newest.diagnoses) return "Investigated: no cause named";
  return "Suspected cause, waiting for a person";
}

export const OUTCOME: Record<string, string> = { diagnosis: "suspected cause", insufficient: "not enough evidence", "no-fault": "no fault found" };

export const PARTS: [letter: string, label: string, sign: 1 | -1][] = [
  ["O", "Failures or extra time start here", 1], ["F", "Fault of its own", 1], ["K", "Several kinds of signals", 1], ["T", "Its signals began first", 1], ["C", "Affected requests pass through", 1], ["E", "Explained by a service it calls", -1], ["N", "Nothing abnormal there", -1], ["L", "Later than others", -1],
];

export const IMPACT: Record<string, { label: string; tone: Tone; order: number }> = {
  "suspected cause": { label: "Suspected cause", tone: "cause", order: 0 }, direct: { label: "Direct impact", tone: "direct", order: 1 }, indirect: { label: "Indirect impact", tone: "indirect", order: 2 },
  "possibly affected": { label: "Possibly affected", tone: "possible", order: 3 }, "separate problem": { label: "Separate problem", tone: "separate", order: 4 }, "no observed fault": { label: "No fault observed", tone: "ok", order: 5 }, "not known": { label: "Not enough evidence", tone: "unknown", order: 6 },
};
export type Tone = "cause" | "direct" | "indirect" | "possible" | "separate" | "ok" | "unknown";

/** The proven calls and the impact labels, for the drawing that also shows pasted incidents. */
export function mapOf(a: Analysis): ServiceMapData {
  const impact = new Map(a.impact.map((i) => [i.service, i]));
  const names = [...new Set([...a.impact.map((i) => i.service), ...a.dependencies.flatMap((d) => [d.caller, d.target])])];
  return {
    source: "measured", deepest: [],
    nodes: names.map((service) => {
      const i = impact.get(service), look = IMPACT[i?.label ?? "not known"] ?? IMPACT["not known"];
      return { service, status: look.tone === "ok" ? "ok" : look.tone === "unknown" ? "no-data" : "trouble", reasons: [], evidence: [], changed: false, role: look.label, tone: look.tone };
    }),
    edges: a.dependencies.map((d) => ({ from: d.caller, to: d.target, calls: d.calls, errors: d.failed, maxMs: null, evidence: d.evidence })),
  };
}

export type Group = "signals" | "logs" | "metrics" | "traces" | "health" | "recovery" | "incident";
export const GROUPS: [Group, string][] = [["signals", "Abnormal signals"], ["logs", "Logs"], ["metrics", "Metrics"], ["traces", "Traces"], ["health", "Service health"], ["recovery", "Recovery"], ["incident", "Incident"]];
export const EVENTS: Record<string, [label: string, group: Group]> = {
  incident: ["Incident", "incident"], created: ["Created in AEGIS", "incident"], "first-signal": ["First signal", "signals"], errors: ["Errors", "signals"], latency: ["Slow", "signals"], logs: ["Logs", "logs"], metric: ["Metric", "metrics"], database: ["Database", "signals"],
  "failed-traces": ["Trace, failed", "traces"], "slow-traces": ["Trace, slow", "traces"], health: ["Health", "health"], "health-change": ["Health", "health"], "telemetry-stops": ["No more data", "health"], recovered: ["Recovery", "recovery"],
};

/** What the reader must know about the data before trusting the answer. Items are ids of the snapshot. */
export function limits(s: Snapshot, late: number | null): { text: string; items: string[] }[] {
  const now = s.coverage.filter((c) => c.window === "incident");
  const pick = (f: (c: Coverage) => boolean) => now.filter(f);
  const names = (x: Coverage[]) => x.slice(0, 6).map((c) => `${c.service} ${c.signal}`).join(", ") + (x.length > 6 ? ` and ${x.length - 6} more` : "");
  const missing = pick((c) => c.status === "missing" && c.usuallySent), gone = pick((c) => c.status === "no longer stored"), arrival = pick((c) => c.arrivalTimeUsed > 0);
  const cut = s.traces.filter((t) => t.window === "incident" && t.incomplete > 0);
  const out = [
    s.scope.preliminary && { text: "Preliminary: the incident was still going on, or had just ended, when the telemetry was read. More data may have arrived.", items: [] },
    !!late && { text: `${late.toLocaleString("en")} record(s) for these times arrived after this investigation. They are not part of it. Run it again to use them.`, items: [] },
    s.noLongerStored.length > 0 && { text: `Expired: part of the telemetry was already deleted when it was read (${s.noLongerStored.join(", ")}).`, items: gone.map((c) => c.id) },
    missing.length > 0 && { text: `Missing: usually sent, but not in this incident: ${names(missing)}. Missing data is not a sign of health.`, items: missing.map((c) => c.id) },
    cut.length > 0 && { text: `Incomplete traces: in ${cut.reduce((a, t) => a + t.incomplete, 0).toLocaleString("en")} of ${cut.reduce((a, t) => a + t.stored, 0).toLocaleString("en")} traces a step is missing.`, items: cut.map((t) => t.id) },
    s.gaps.length > 0 && { text: `${s.gaps.length} gap(s) in the metrics. Nothing was filled in.`, items: s.gaps.map((g) => g.id) },
    arrival.length > 0 && { text: `Some records have no usable time of their own, so their arrival time was used: ${names(arrival)}.`, items: arrival.map((c) => c.id) },
    s.shortened.length > 0 && { text: `Too much data for one run, so a part was used: ${s.shortened.map((x) => `${x.what} ${x.used.toLocaleString("en")} of ${x.available.toLocaleString("en")}`).join("; ")}.`, items: [] },
    Object.keys(s.leftOut).length > 0 && { text: `Left out of the saved evidence because of its size, never something that a statement names: ${Object.entries(s.leftOut).map(([k, v]) => `${v} ${k}`).join(", ")}.`, items: [] },
    { text: s.requestCoverage.text, items: s.traces.map((t) => t.id) },
  ];
  return out.filter((x) => !!x);
}

/** Received telemetry in the incident window: one row per service. */
export function availability(s: Snapshot): { service: string; signals: Partial<Record<string, Coverage>> }[] {
  const rows = new Map<string, Partial<Record<string, Coverage>>>();
  for (const c of s.coverage) if (c.window === "incident") rows.set(c.service, { ...rows.get(c.service), [c.signal]: c });
  return [...rows].map(([service, signals]) => ({ service, signals }));
}

/** Items behind one named cause: its points and impact, and what was observed at that service. */
export function behind(a: Analysis, service: string): string[] {
  const p = a.problems.find((x) => x.causes.some((c) => c.service === service));
  const c = p?.candidates.find((x) => x.service === service), cause = p?.causes.find((x) => x.service === service);
  return [...new Set([...(cause?.evidence ?? []), ...[...(c?.supports ?? []), ...(c?.opposes ?? [])].flatMap((r) => r.evidence), ...a.observed.filter((o) => o.service === service).flatMap((o) => o.evidence)])];
}

// ---------- related incidents ----------

export type RelReason = { text: string; evidence: Record<string, string[]>; points?: number };
export type Compared = {
  a: string; b: string; comparable: boolean; relation: string | null; points: number; same: RelReason[]; different: RelReason[]; why?: string[]; meaning?: string; note?: string; rules?: { version: string }; investigations?: Record<string, string | null>;
};
export type Related = {
  incident: { id: string; title: string; start: string; end: string | null }; type: string; relation: string; meaning: string; points: number; note: string; same: RelReason[]; different: RelReason[]; investigations: Record<string, string>;
  state: "suggested" | "accepted" | "rejected"; revision: number; decidedBy: string | null; decidedAt: string | null; rejectedBefore: number; warnings: string[]; rules: { version: string };
};
export type RelatedList = { incidentId: string; suggestions: Related[]; moreSuggestions: number; accepted: Related[]; rejected: Related[]; repeatedPattern: { incidents: string[]; text: string } | null };
export const RELATION: Record<string, string> = { duplicate: "DUPLICATE", "shared cause": "SHARED CAUSE · SEPARATE INCIDENTS", similar: "SIMILAR · SEPARATE INCIDENTS", unrelated: "UNRELATED" };
