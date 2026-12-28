// What the remediation API answers, and the pure rules of its page. The server decides everything again; these only choose what to show.
import type { Release } from "./workbenchView";
export type Action = { id: string; name: string; description: string; targetType: string; preconditions: string[]; requiredPermissions: string[]; expectedImpact: string; risk: string; risks: string[]; timeoutSeconds: number; dryRun: boolean; executable: boolean; whyNotExecutable: string | null; verification: string; rollback: string };
export type Said = { service: string; text: string; evidence: string[]; label?: string; signal?: string };
export type Recommendation = {
  hypothesisIndex: number; action: Action; target: string; environment: string; source: string; cause: { title: string; service: string; failure: string; confidence: string; confidenceReasons: string[] }; why: string;
  strength: "weak" | "moderate" | "strong"; strengthReason: string; observed: Said[]; affected: Said[]; evidence: string[]; expected: string; risk: { level: string; factors: string[] }; sideEffects: string[]; limits: string[];
  executable: boolean; whyNotExecutable: string | null; sha256: string;
  release?: Release & { firstFailure: string; secondsBefore: number }; // only for taking a version back
};
export type Condition = { id: string; text: string; ok: boolean; detail: string };
export type Run = {
  id: string; kind: "dry-run" | "execution"; simulation: boolean; state: string; operator: string; startedAt: string; endedAt: string | null; error: string | null;
  result: { would?: string; conditions?: Condition[]; expected?: string; risks?: string[]; verification?: string; rollback?: string; answer?: { startedBefore?: string; startedAfter?: string; version?: string; commit?: string; takenBack?: string; branch?: string } };
  watch?: { start: string; end: string; checkFrom: string }; canBeChecked?: boolean;
};
export type Figures = { requests: number; failed: number; failedShare: number | null; p95Ms: number | null; errorLines: number };
export type Check = {
  id: string; verdict: string | null; checkedBy: string; at: string; sha256: string; checksumOk: boolean;
  content: null | { reason: string; windows: Record<"usual" | "before" | "after", { start: string; end: string }>; signals: { service: string; signal: string; label: string; before: string; after: string; state: string }[]; measured: ({ service: string } & Record<"usual" | "before" | "after", Figures>)[]; newTrouble: Said[]; limits: string[]; evidence: { record: string; window: string; service: string; at: string; text: string }[] };
};
export type State = "pending" | "approved" | "rejected" | "executing" | "completed" | "failed" | "cancelled";
export type Request = {
  id: string; investigationId: string; hypothesisIndex: number; target: string; environment: string; risk: string; recommendation: Recommendation; state: State; stateLabel: string; revision: number;
  requestedBy: string; requestedAt: string; decidedBy: string | null; decidedAt: string | null; decisionReason: string | null; selfApproved: boolean; approvalExpiresAt: string | null; approvalExpired: boolean; cancelledBy: string | null; cancelReason: string | null;
  dryRuns: Run[]; execution: Run | null; verifications: Check[];
};
export type RemediationView = {
  investigationId: string | null; diagnosis: string; confirmedIndex: number | null; blockedBy: string | null; recommendations: Recommendation[]; insufficient: { text: string; missing: { text: string; wouldHelp: string }[] } | null;
  executor: { connected: boolean; reason: string | null; environment: string }; requests: Request[]; rules: { approvalMinutes: number; dryRunMinutes: number };
};
export type HistoryRun = { id: string; simulation: boolean; state: string; operator: string; startedAt: string; incidentId: string; incidentTitle: string; environment: string; action: string; target: string; approvedBy: string | null; verification: string | null; error: string | null };

/** A sign and a look for every state, so that no two are told apart by colour only. */
export const LOOK: Record<string, [sign: string, look: string]> = {
  pending: ["◌", "!border !border-dashed !border-[#050505] !bg-transparent"],
  approved: ["✓", "!bg-[#e048c4] !text-[#050505]"],
  rejected: ["✕", "!border !border-[#050505] !bg-transparent"],
  executing: ["▶", "active-glow !bg-[#e048c4] !text-[#050505]"],
  completed: ["■", "badge-ink"],
  failed: ["!", "!bg-[#a3261c] !text-white"],
  cancelled: ["–", "!bg-transparent !text-[rgba(5,5,5,0.68)]"],
  recovered: ["✓", "!bg-[#1d6b43] !text-white"],
  "partially recovered": ["◐", "!bg-[#f2c14b] !text-[#050505]"],
  "not recovered": ["✕", "!bg-[#a3261c] !text-white"],
  "insufficient evidence": ["?", "!border !border-dashed !border-[#050505] !bg-transparent"],
};

export const RUN_WORD: Record<string, string> = { passed: "All conditions are met", blocked: "Not possible now", running: "Running", succeeded: "Done", failed: "Failed", "timed-out": "No answer in time", unknown: "Result not known" };

export const STEPS = ["Recommended", "Approved", "Dry run", "Executed", "Recovery checked"] as const;
/** How many of the steps are done, for the line above a request. */
export function stepsDone(q: Request): boolean[] {
  return [true, !!q.decidedAt && q.state !== "rejected", !!usableDryRun(q), !!q.execution?.endedAt && q.execution.canBeChecked !== false, q.verifications.length > 0];
}

/** The dry run that counts for an execution: the newest one, if it passed after the approval. The server also looks at its age. */
export function usableDryRun(q: Request): Run | null {
  const last = q.dryRuns.at(-1);
  return last && last.state === "passed" && q.decidedAt && q.state !== "rejected" && last.startedAt >= q.decidedAt ? last : null;
}

type Can = (permission: string) => boolean;
/** What this person can do now with this request. */
export function options(q: Request, can: Can, me: string | null): { decide: boolean; cancel: boolean; dryRun: boolean; execute: boolean; check: boolean; hint: string | null } {
  const open = q.state === "pending" || q.state === "approved", live = q.state === "approved" && !q.approvalExpired, able = q.recommendation.executable;
  const hint = q.state === "pending" && !can("remediation:approve") ? "Your role cannot approve or reject. An owner, admin, manager or SRE decides."
    : q.approvalExpired ? "The approval has ended. Request the action again."
    : live && !able ? `Dry run only. ${q.recommendation.whyNotExecutable ?? ""}`
    : live && !can("remediation:execute") ? "Your role cannot execute."
    : live && !usableDryRun(q) ? "Before the execution, a dry run has to pass after the approval."
    : null;
  return {
    decide: q.state === "pending" && can("remediation:approve"), cancel: open && (can("remediation:approve") || (can("investigate") && q.requestedBy === me)), dryRun: open && can("investigate"),
    execute: live && able && can("remediation:execute") && !!usableDryRun(q), check: !!q.execution?.canBeChecked && can("investigate"), hint,
  };
}

/** Seconds until the recovery can be checked; 0 when it can. */
export const waitFor = (checkFrom: string | undefined, now: number) => (checkFrom ? Math.max(0, Math.ceil((Date.parse(checkFrom) - now) / 1000)) : 0);
export const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
export const figures = (f: Figures) => `${f.requests} requests, ${f.failed} failed${f.failedShare === null ? "" : ` (${(f.failedShare * 100).toFixed(f.failedShare > 0 && f.failedShare < 0.1 ? 1 : 0)}%)`}${f.p95Ms === null ? "" : `, slowest 5% from ${Math.round(f.p95Ms)} ms`}, ${f.errorLines} error lines`;
