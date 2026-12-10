import { appendAudit, readAudit } from "@/lib/audit";
import { checkTransition, gateState } from "@/lib/decisions";
import { parseTelemetryText } from "@/lib/intake";
import { compareRecovery } from "@/lib/recovery";
import { loadIncidents } from "@/lib/store";
import { redactItems } from "@/lib/telemetry";

export const dynamic = "force-dynamic";

// After a human applies an approved change, compare telemetry from the earlier window with a later window for the diagnosed service.
export async function POST(request: Request) {
  let b: { incidentId?: string; service?: string; afterText?: string };
  try {
    b = await request.json();
  } catch {
    return Response.json({ error: "invalid JSON" }, { status: 400 });
  }
  const incident = loadIncidents().find((i) => i.id === b.incidentId);
  if (!incident) return Response.json({ error: "unknown incident" }, { status: 404 });
  if (!b.service?.trim()) return Response.json({ error: "service is required" }, { status: 400 });
  const state = gateState(readAudit(incident.id));
  const refusal = checkTransition(state, "recovery_check");
  if (refusal) return Response.json({ error: refusal, state }, { status: 409 });
  const lines = (b.afterText ?? "").split(/\r?\n/).filter((l) => l.trim());
  if (lines.length > 200) return Response.json({ error: "At most 200 telemetry lines." }, { status: 400 });
  const after = redactItems(parseTelemetryText(b.afterText ?? "").items);
  const report = compareRecovery(redactItems(incident.telemetry), after, b.service.trim().toLowerCase());
  const entry = appendAudit({ incidentId: incident.id, action: "recovery_check", detail: `Recovery check on ${report.service}: ${report.verdict}. ${report.reason}` });
  return Response.json({ report, entry });
}
