import { investigate } from "@/lib/investigate";
import { baselineRaw } from "@/lib/baseline";
import { loadIncidents } from "@/lib/store";
import { rankOf, summarize, costPerIncident, RunScore } from "@/lib/score";
import { EvalResults, EvalRow, loadResults, saveResults } from "@/lib/results";

export const dynamic = "force-dynamic";
export const maxDuration = 300;

export async function GET() {
  return Response.json({ results: loadResults() });
}

// Runs AEGIS and the raw-log baseline on every collected incident that has ground truth, same telemetry for both.
export async function POST() {
  const key = process.env.GEMINI_API_KEY;
  const model = process.env.GEMINI_MODEL || "gemini-2.5-flash";
  const priceIn = process.env.GEMINI_PRICE_IN_PER_M ? Number(process.env.GEMINI_PRICE_IN_PER_M) : undefined;
  const priceOut = process.env.GEMINI_PRICE_OUT_PER_M ? Number(process.env.GEMINI_PRICE_OUT_PER_M) : undefined;

  const incidents = loadIncidents().filter((i) => i.source === "collected" && i.groundTruth);
  if (!incidents.length) {
    return Response.json(
      { error: "No collected incidents with ground truth. Run the fault harness first (harness/README.md)." },
      { status: 400 },
    );
  }

  const aegisRuns: RunScore[] = [];
  const baseRuns: RunScore[] = [];
  const rows: EvalRow[] = [];
  let aegisMode: "gemini" | "offline-heuristic" = key ? "gemini" : "offline-heuristic";

  for (const inc of incidents) {
    const truth = inc.groundTruth!.rootCauseService;
    const faultId = inc.groundTruth!.faultId;

    const a = await investigate(inc);
    if (a.mode !== "gemini") aegisMode = "offline-heuristic"; // any fallback taints the run, so label it honestly
    const aPred = [...new Set(a.hypotheses.map((h) => h.service))].slice(0, 3);
    const aRank = rankOf(aPred, truth);
    aegisRuns.push({ incidentId: inc.id, faultId, truth, predicted: aPred, rank: aRank, ms: a.latencyMs, tokensIn: a.tokensIn, tokensOut: a.tokensOut });

    let bPred: string[] | null = null;
    let bRank: number | null = null;
    let bErr: string | undefined;
    if (key) {
      try {
        const b = await baselineRaw(inc, key, model);
        bPred = b.services;
        const r = rankOf(b.services, truth);
        bRank = Number.isFinite(r) ? r : null;
        baseRuns.push({ incidentId: inc.id, faultId, truth, predicted: b.services, rank: r, ms: b.latencyMs, tokensIn: b.tokensIn, tokensOut: b.tokensOut });
      } catch (e) {
        bErr = (e as Error).message;
        baseRuns.push({ incidentId: inc.id, faultId, truth, predicted: [], rank: Infinity, ms: 0, error: bErr }); // failure counts as a miss
      }
    }
    rows.push({ incidentId: inc.id, faultId, truth, aegis: aPred, baseline: bPred, aegisRank: Number.isFinite(aRank) ? aRank : null, baselineRank: bRank, baselineError: bErr });
  }

  const aSum = summarize(aegisRuns);
  const bSum = key ? summarize(baseRuns) : null;
  const notes: string[] = [];
  if (!key) notes.push("No GEMINI_API_KEY: only the offline rule-based analyzer ran; there is no model baseline to compare against.");
  else if (aegisMode !== "gemini") notes.push("At least one AEGIS run fell back to offline rules after a Gemini failure.");
  if (priceIn === undefined || priceOut === undefined) notes.push("Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.");
  if (incidents.length < 12) notes.push(`Only ${incidents.length} scored incident(s); the planned set is 12.`);

  const results: EvalResults = {
    at: new Date().toISOString(),
    scored: incidents.length,
    model: key ? model : null,
    aegis: { mode: aegisMode, summary: aSum, costPerIncident: costPerIncident(aSum, priceIn, priceOut) },
    baseline: bSum ? { summary: bSum, costPerIncident: costPerIncident(bSum, priceIn, priceOut) } : null,
    notes,
    rows,
  };
  saveResults(results);
  return Response.json({ results });
}
