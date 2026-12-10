import { randomUUID } from "node:crypto";
import { validateIntake } from "@/lib/intake";
import { saveSubmitted } from "@/lib/store";

export const dynamic = "force-dynamic";

// Free-form alert intake. Telemetry is optional text lines; everything is bounded and later redacted before any model call.
export async function POST(request: Request) {
  let body: Record<string, unknown>;
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: "invalid JSON" }, { status: 400 });
  }
  const v = validateIntake(body);
  if (!v.ok) return Response.json({ error: v.error }, { status: 400 });
  const saved = saveSubmitted({
    id: `sub-${randomUUID().slice(0, 8)}`,
    title: v.title,
    window: v.window,
    alerts: v.alerts,
    telemetry: v.telemetry,
    note: "Submitted by a user through the intake form; no ground truth.",
  });
  return Response.json({
    incident: { id: saved.id, title: saved.title, window: saved.window, alerts: saved.alerts, source: saved.source },
    parsedItems: v.telemetry.length,
    skippedLines: v.skipped,
    warning: v.telemetry.length === 0 ? "No telemetry parsed: the investigation will have nothing to cite." : undefined,
  });
}
