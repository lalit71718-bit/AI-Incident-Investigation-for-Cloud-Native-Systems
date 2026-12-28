import { callGemini, investigate } from "@/lib/investigate";
import { baselineRaw } from "@/lib/baseline";
import { type CallRecord, identityGuard, ModelIdentityError, type OnCall, type Preflight, requirePreflight, requireVerified, summarizeIdentity } from "@/lib/modelIdentity";
import { engineInput } from "@/lib/isolation";
import { loadIncidents } from "@/lib/store";
import { rankOf, summarize, costPerIncident, type RunScore } from "@/lib/score";
import { type EvalResults, type EvalRow, loadResults, saveResults, publicResults } from "@/lib/results";

export const dynamic = "force-dynamic";
export const maxDuration = 300;

export async function GET() {
  return Response.json({ results: loadResults() });
}

// Runs AEGIS and the raw-log baseline on every collected incident that has ground truth, same telemetry for both.
// With a key, a preflight check runs first and the run stops as soon as another model than the approved one answers: no scores, nothing saved.
// ?acceptServedModel=<exact name> allows exactly that served model instead.
export async function POST(request: Request) {
  try {
    return await evaluate(new URL(request.url).searchParams.get("acceptServedModel") || null);
  } catch (e) {
    if (!(e instanceof ModelIdentityError)) throw e;
    return Response.json({ error: e.message, stopped: { status: "INCOMPLETE", reason: e.message, stoppedBy: e.record, preflight: e.preflight } }, { status: 409 });
  }
}

async function evaluate(override: string | null) {
  const key = process.env.GEMINI_API_KEY;
  const model = process.env.GEMINI_MODEL || "gemini-3.5-flash-lite";
  const priceIn = process.env.GEMINI_PRICE_IN_PER_M ? Number(process.env.GEMINI_PRICE_IN_PER_M) : undefined;
  const priceOut = process.env.GEMINI_PRICE_OUT_PER_M ? Number(process.env.GEMINI_PRICE_OUT_PER_M) : undefined;

  const incidents = loadIncidents().filter((i) => i.source === "collected" && i.groundTruth);
  if (!incidents.length) {
    return Response.json(
      { error: "No collected incidents with ground truth. Run the fault harness first (harness/README.md)." },
      { status: 400 },
    );
  }

  let checked: Preflight | null = null;
  let guard: OnCall | undefined;
  if (key) {
    checked = await requirePreflight(key, model, callGemini, override);
    guard = identityGuard(checked.expectedServedModel);
  }

  const aegisRuns: RunScore[] = [];
  const baseRuns: RunScore[] = [];
  const rows: EvalRow[] = [];
  let aegisMode: "gemini" | "offline-heuristic" = key ? "gemini" : "offline-heuristic";

  for (const [n, { groundTruth, ...stored }] of incidents.entries()) {
    const id = `case-${String(n + 1).padStart(2, "0")}`;
    const inc = engineInput(stored, id); // the diagnosis engine never receives the answer, nor the id or note that hint at it
    const truth = groundTruth!.rootCauseService;
    const faultId = groundTruth!.faultId;
    const calls: CallRecord[] = [];
    const onCall: OnCall = (r) => {
      calls.push(r);
      guard?.(r);
    };

    const a = await investigate(inc, undefined, onCall);
    if (a.mode !== "gemini") aegisMode = "offline-heuristic"; // any fallback taints the run, so label it honestly
    const aPred = [...new Set(a.hypotheses.map((h) => h.service))].slice(0, 3);
    // The offline rules answering for a failed model is a miss of the model.
    const aFail = !checked ? null : a.mode === "gemini" ? null : (a.note ?? "no model answer");
    if (checked && !aFail) requireVerified(a.geminiCalls ?? [], checked.expectedServedModel);
    const aRank = aFail ? Infinity : rankOf(aPred, truth);
    aegisRuns.push({ incidentId: inc.id, faultId, truth, predicted: aPred, rank: aRank, ms: a.latencyMs, tokensIn: a.tokensIn, tokensOut: a.tokensOut, tokensThinking: a.tokenUsage?.thinking, error: aFail ?? undefined });

    let bPred: string[] | null = null;
    let bRank: number | null = null;
    let bErr: string | undefined;
    if (key && checked) {
      try {
        const b = await baselineRaw(inc, key, model, onCall);
        requireVerified(b.geminiCalls, checked.expectedServedModel);
        bPred = b.services;
        const r = rankOf(b.services, truth);
        bRank = Number.isFinite(r) ? r : null;
        baseRuns.push({ incidentId: inc.id, faultId, truth, predicted: b.services, rank: r, ms: b.latencyMs, tokensIn: b.tokensIn, tokensOut: b.tokensOut, tokensThinking: b.tokenUsage.thinking });
      } catch (e) {
        if (e instanceof ModelIdentityError) throw e; // stops the whole run; an ordinary failure below only counts as a miss
        bErr = (e as Error).message;
        baseRuns.push({ incidentId: inc.id, faultId, truth, predicted: [], rank: Infinity, ms: 0, error: bErr }); // failure counts as a miss
      }
    }
    rows.push({ case: id, aegisMode: a.mode, aegisFailure: aFail, baselineRan: bPred !== null, aegisRank: Number.isFinite(aRank) ? aRank : null, baselineRank: bRank, baselineError: bErr, geminiCalls: calls });
  }

  const aSum = summarize(aegisRuns);
  const bSum = key ? summarize(baseRuns) : null;
  const notes: string[] = [];
  if (!key) notes.push("No GEMINI_API_KEY: only the offline rule-based analyzer ran; there is no model baseline to compare against.");
  else if (aegisMode !== "gemini") notes.push("At least one AEGIS run fell back to offline rules after a Gemini failure; it counts as a miss.");
  if (priceIn === undefined || priceOut === undefined) notes.push("Set GEMINI_PRICE_IN_PER_M and GEMINI_PRICE_OUT_PER_M to report cost; none is assumed.");
  if (override) notes.unshift(`MODEL OVERRIDE: the served model ${override} was accepted explicitly.`);
  if (incidents.length < 12) notes.push(`Only ${incidents.length} scored incident(s); the planned set is 12.`);

  const results: EvalResults = {
    at: new Date().toISOString(),
    scored: incidents.length,
    model: key ? model : null,
    modelIdentity: checked ? { ...summarizeIdentity(rows.flatMap((r) => r.geminiCalls ?? [])), expected: checked.expectedServedModel, override, preflight: checked } : null,
    aegis: { mode: aegisMode, summary: aSum, costPerIncident: costPerIncident(aSum, priceIn, priceOut) },
    baseline: bSum ? { summary: bSum, costPerIncident: costPerIncident(bSum, priceIn, priceOut) } : null,
    notes,
    rows,
  };
  saveResults(results);
  return Response.json({ results: publicResults(results) });
}
