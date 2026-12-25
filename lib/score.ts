// Pure scoring helpers (no imports, so they can be unit-tested with plain Node).

export function normService(s: string): string {
  return s
    .toLowerCase()
    .replace(/[\s_-]+/g, "")
    .replace(/service$/, "");
}

export function rankOf(predicted: string[], truth: string): number {
  const t = normService(truth);
  const i = predicted.findIndex((p) => normService(p) === t);
  return i === -1 ? Infinity : i + 1;
}

export type RunScore = {
  incidentId: string;
  faultId: string;
  truth: string;
  predicted: string[];
  rank: number; // Infinity = miss
  ms: number;
  tokensIn?: number;
  tokensOut?: number;
  tokensThinking?: number | null; // null or absent: not reported
  error?: string;
};

export type Summary = {
  n: number;
  failed: number;
  top1: number | null; // fraction, over runs that produced an answer or failed (failures count as misses)
  top3: number | null;
  medianMs: number | null;
  tokensInPerIncident: number | null;
  tokensOutPerIncident: number | null;
  tokensThinkingPerIncident?: number | null; // absent on older results
};

const median = (xs: number[]) => {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);

export function summarize(runs: RunScore[]): Summary {
  const n = runs.length;
  if (!n) return { n: 0, failed: 0, top1: null, top3: null, medianMs: null, tokensInPerIncident: null, tokensOutPerIncident: null, tokensThinkingPerIncident: null };
  return {
    n,
    failed: runs.filter((r) => r.error).length,
    top1: runs.filter((r) => r.rank <= 1).length / n,
    top3: runs.filter((r) => r.rank <= 3).length / n,
    medianMs: median(runs.map((r) => r.ms)),
    tokensInPerIncident: mean(runs.flatMap((r) => (r.tokensIn !== undefined ? [r.tokensIn] : []))),
    tokensOutPerIncident: mean(runs.flatMap((r) => (r.tokensOut !== undefined ? [r.tokensOut] : []))),
    tokensThinkingPerIncident: mean(runs.flatMap((r) => (typeof r.tokensThinking === "number" ? [r.tokensThinking] : []))),
  };
}

// Cost only when the user supplied prices (USD per million tokens); never guessed. Thinking tokens are billed as output but are not part of tokensOut.
export function costPerIncident(s: Summary, priceInPerM?: number, priceOutPerM?: number): number | null {
  if (priceInPerM === undefined || priceOutPerM === undefined) return null;
  if (s.tokensInPerIncident === null) return null;
  return (s.tokensInPerIncident * priceInPerM + ((s.tokensOutPerIncident ?? 0) + (s.tokensThinkingPerIncident ?? 0)) * priceOutPerM) / 1e6;
}
