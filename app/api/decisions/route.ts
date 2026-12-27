import { appendAudit, readAudit } from "@/lib/audit";
import { Action, checkConfirm, checkTransition, gateState } from "@/lib/decisions";
import { loadIncidents } from "@/lib/store";

export const dynamic = "force-dynamic";

const HUMAN: Action[] = ["confirm", "reject", "correct", "approve", "block"];

export async function GET(request: Request) {
  const incidentId = new URL(request.url).searchParams.get("incidentId") ?? undefined;
  const entries = readAudit(incidentId);
  return Response.json({ entries, state: incidentId ? gateState(entries) : undefined });
}

// The server owns the approval gate: approve/block are refused unless the diagnosis was confirmed or corrected first.
export async function POST(request: Request) {
  let b: { incidentId?: string; action?: Action; hypothesisIndex?: number; title?: string; correction?: { service?: string; cause?: string } };
  try {
    b = await request.json();
  } catch {
    return Response.json({ error: "invalid JSON" }, { status: 400 });
  }
  if (!b.incidentId || !loadIncidents().some((i) => i.id === b.incidentId)) return Response.json({ error: "unknown incident" }, { status: 404 });
  if (!b.action || !HUMAN.includes(b.action)) return Response.json({ error: "unknown action" }, { status: 400 });
  let correction: { service: string; cause: string } | undefined;
  if (b.action === "correct") {
    const service = b.correction?.service?.trim().slice(0, 80);
    const cause = b.correction?.cause?.trim().slice(0, 300);
    if (!service || !cause) return Response.json({ error: "A correction needs a service and a cause." }, { status: 400 });
    correction = { service, cause };
  }
  const earlier = readAudit(b.incidentId);
  const before = gateState(earlier);
  const refusal = checkTransition(before, b.action) ?? (b.action === "confirm" ? checkConfirm(earlier) : null);
  if (refusal) return Response.json({ error: refusal, state: before }, { status: 409 });
  const detail =
    b.action === "approve"
      ? `Dry-run approved for: ${b.title ?? "diagnosis"} (nothing executed; no cluster credentials)`
      : b.action === "block"
        ? `Remediation blocked for: ${b.title ?? "diagnosis"}`
        : b.action === "correct"
          ? `Diagnosis corrected to ${correction!.service}: ${correction!.cause}`
          : `Diagnosis ${b.action === "confirm" ? "confirmed" : "rejected"}: ${b.title ?? ""}`;
  const entry = appendAudit({ incidentId: b.incidentId, action: b.action, detail, hypothesisIndex: b.hypothesisIndex, correction });
  const entries = readAudit(b.incidentId);
  return Response.json({ entry, entries, state: gateState(entries) });
}
