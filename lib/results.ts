import fs from "node:fs";
import path from "node:path";
import type { Summary } from "./score";
import type { CallRecord, IdentitySummary, Preflight } from "./modelIdentity";

export type EvalRow = {
  incidentId: string;
  faultId: string;
  truth: string;
  aegis: string[];
  baseline: string[] | null;
  aegisRank: number | null; // null = miss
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
  notRun?: { faultId: string; type: string; rootCauseService: string }[];
  notes: string[];
  rows: EvalRow[];
};

const file = () => path.join(process.cwd(), "data", "results.json");

export function loadResults(): EvalResults | null {
  try {
    return JSON.parse(fs.readFileSync(file(), "utf8")) as EvalResults;
  } catch {
    return null;
  }
}

export function saveResults(r: EvalResults) {
  fs.mkdirSync(path.dirname(file()), { recursive: true });
  fs.writeFileSync(file(), JSON.stringify(r, null, 2));
}
