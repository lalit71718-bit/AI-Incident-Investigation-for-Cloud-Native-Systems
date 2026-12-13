import { readAudit } from "@/lib/audit";

export const dynamic = "force-dynamic";

const COLUMNS = ["at", "incidentId", "action", "actor", "detail", "hypothesisIndex", "correction"] as const;

// Local-mode twin of the backend's /api/audit/export: the audit trail of one incident as JSON or CSV.
export async function GET(request: Request) {
  const q = new URL(request.url).searchParams;
  const incidentId = q.get("incidentId");
  const format = q.get("format") ?? "json";
  if (!incidentId) return Response.json({ error: "incidentId is required" }, { status: 400 });
  if (format !== "json" && format !== "csv") return Response.json({ error: "format must be json or csv" }, { status: 400 });
  const entries = readAudit(incidentId);
  const name = `aegis-audit-${incidentId.replace(/[^\w-]/g, "").slice(0, 60)}.${format}`;
  const headers = { "Content-Disposition": `attachment; filename="${name}"`, "Cache-Control": "no-store" };
  if (format === "json") return Response.json({ incidentId, entries }, { headers });
  const cell = (v: unknown) => {
    let s = v === undefined || v === null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
    if (/^[=+\-@]/.test(s)) s = `'${s}`; // spreadsheet programs would run these as formulas
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const csv = [COLUMNS.join(","), ...entries.map((e) => COLUMNS.map((k) => cell(e[k])).join(","))].join("\r\n");
  return new Response(csv + "\r\n", { headers: { ...headers, "Content-Type": "text/csv; charset=utf-8" } });
}
