import { redactItems } from "@/lib/telemetry";
import { investigate } from "@/lib/investigate";
import { loadIncidents } from "@/lib/store";
import { appendAudit } from "@/lib/audit";

export const dynamic = "force-dynamic";

export async function GET() {
  // Only metadata: no ground truth, no hidden notes, no raw telemetry.
  return Response.json({
    incidents: loadIncidents().map((i) => ({ id: i.id, title: i.title, window: i.window, alerts: i.alerts, source: i.source })),
    geminiConfigured: Boolean(process.env.GEMINI_API_KEY),
  });
}

export async function POST(request: Request) {
  let body: { incidentId?: string };
  try {
    body = await request.json();
  } catch {
    return Response.json({ error: "invalid JSON" }, { status: 400 });
  }
  const incident = loadIncidents().find((i) => i.id === body.incidentId);
  if (!incident) return Response.json({ error: "unknown incident" }, { status: 404 });
  const stream = new URL(request.url).searchParams.get("stream") === "1";
  const finish = (result: Awaited<ReturnType<typeof investigate>>) => {
    appendAudit({ incidentId: incident.id, action: "investigation_run", detail: `Investigation run (${result.mode === "gemini" ? result.model : "offline rules"}); ${result.hypotheses.length} hypotheses` });
    return { ...result, source: incident.source, telemetry: redactItems(incident.telemetry) }; // the browser only ever sees redacted text
  };
  if (!stream) return Response.json(finish(await investigate(incident)));

  // NDJSON stream: one line per pipeline step as it happens, then the final result.
  const enc = new TextEncoder();
  const out = new ReadableStream({
    async start(controller) {
      const send = (o: unknown) => controller.enqueue(enc.encode(JSON.stringify(o) + "\n"));
      try {
        const result = await investigate(incident, (s) => send({ type: "step", ...s }));
        send({ type: "result", result: finish(result) });
      } catch (e) {
        send({ type: "error", error: (e as Error).message });
      }
      controller.close();
    },
  });
  return new Response(out, { headers: { "Content-Type": "application/x-ndjson", "Cache-Control": "no-store" } });
}
