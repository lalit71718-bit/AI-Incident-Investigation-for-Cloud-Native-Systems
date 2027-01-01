// Decision state machine. Pure: the server route feeds it the stored audit entries and persists what it allows.
export type Action = "investigation_run" | "confirm" | "reject" | "correct" | "approve" | "block" | "recovery_check" | "acknowledge" | "incident_submitted" | "investigation_refused" | "investigation_failed" | "remediation_requested" | "remediation_approved" | "remediation_rejected" | "remediation_cancelled" | "remediation_dry_run" | "remediation_started" | "remediation_finished" | "remediation_verified" | "remediation_refused" | "related_accepted" | "related_rejected" | "related_reopened" | "related_suggested_again"; // acknowledge: "I have seen this fault". It confirms no cause and changes no state

export type AuditEntry = {
  id: string;
  at: string; // ISO time, set by the server
  incidentId: string;
  action: Action;
  actor: string; // no auth in the prototype: a label, not an identity
  detail: string;
  hypothesisIndex?: number;
  correction?: { service: string; cause: string };
};

export type GateState = "no-diagnosis" | "confirmed" | "corrected" | "rejected" | "approved" | "blocked";

// Only decisions after the latest investigation run count, so a new run resets the gate.
export function gateState(entries: AuditEntry[]): GateState {
  let state: GateState = "no-diagnosis";
  for (const e of entries) {
    if (e.action === "investigation_run") state = "no-diagnosis";
    else if (e.action === "confirm") state = "confirmed";
    else if (e.action === "correct") state = "corrected";
    else if (e.action === "reject") state = "rejected";
    else if (e.action === "approve") state = "approved";
    else if (e.action === "block") state = "blocked";
  }
  return state;
}

// Only a diagnosis that the latest investigation named can be confirmed.
export function checkConfirm(entries: AuditEntry[]): string | null {
  const run = entries.filter((e) => e.action === "investigation_run").at(-1);
  if (!run) return "Run an investigation first: there is no diagnosis to confirm.";
  return /; 0 hypotheses$/.test(run.detail) ? "The newest investigation named no root cause, so there is nothing to confirm. You can enter the cause yourself." : null;
}

export function checkTransition(state: GateState, action: Action): string | null {
  if (action === "approve" || action === "block") {
    if (state === "confirmed" || state === "corrected") return null;
    if (state === "approved" || state === "blocked") return `This proposal was already ${state}.`;
    return "Approval needs a confirmed or corrected diagnosis first.";
  }
  if (action === "confirm" || action === "reject" || action === "correct") {
    if (state === "approved") return "A dry run was already approved; run a new investigation to decide again.";
    return null;
  }
  if (action === "recovery_check") return state === "approved" ? null : "A recovery check needs an approved action.";
  return null;
}
