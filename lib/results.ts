import fs from "node:fs";
import path from "node:path";
import type { Summary } from "./score";
import type { CallRecord, IdentitySummary, Preflight } from "./modelIdentity";

export type EvalRow = {
  case: string; // neutral: the incident id would name the fault
  aegisMode?: string;
  aegisRank: number | null; // null = miss
  aegisFailure?: string | null; // why no model answer counts
  baselineRan: boolean;
  baselineRank: number | null;
  baselineError?: string;
  geminiCalls?: CallRecord[]; // absent on older results: the served model was not recorded
};

export type EvalResults = {
  at: string;
  scored: number; // incidents with ground truth
  model: string | null; // requested model
  modelIdentity?: (IdentitySummary & { expected?: string; override?: string | null; preflight?: Preflight }) | null;
  aegis: {
    mode: "gemini" | "offline-heuristic";
    summary: Summary;
    costPerIncident: number | null;
    citation?: { refs: number; verified: number; rate: number | null; hypotheses: number; fullyVerified: number };
    retries?: number;
    modelFailures?: number;
  };
  baseline: { summary: Summary; costPerIncident: number | null } | null;
  scope?: string;
  notRun?: { faultId: string }[];
  notes: string[];
  rows: EvalRow[];
};

const file = () => path.join(process.cwd(), "data", "results.json");

const ROW_FIELDS = ["case", "aegisMode", "aegisRank", "aegisFailure", "baselineRan", "baselineRank", "baselineError", "geminiCalls"] as const;

/** Results without the correct answers (and without the given ones: "rank 1" next to an answer gives the correct one away).
 * Results saved before this rule still hold them; the file is not changed, only what is shown. */
export function publicResults(r: EvalResults): EvalResults {
  const rows = (r.rows ?? []).map((x, i) => {
    const old = x as EvalRow & { baseline?: unknown };
    const full = { ...x, case: x.case ?? `case-${String(i + 1).padStart(2, "0")}`, baselineRan: x.baselineRan ?? Array.isArray(old.baseline) };
    return Object.fromEntries(ROW_FIELDS.filter((k) => full[k] !== undefined).map((k) => [k, full[k]])) as EvalRow;
  });
  return { ...r, rows, ...(r.notRun ? { notRun: r.notRun.map(({ faultId }) => ({ faultId })) } : {}) };
}

export function loadResults(): EvalResults | null {
  try {
    return publicResults(JSON.parse(fs.readFileSync(file(), "utf8")) as EvalResults);
  } catch {
    return null;
  }
}

export function saveResults(r: EvalResults) {
  fs.mkdirSync(path.dirname(file()), { recursive: true });
  fs.writeFileSync(file(), JSON.stringify(publicResults(r), null, 2));
}
