import type { EvalResults } from "@/lib/results";

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "pending" : `${Math.round(v * 100)}%`);
const sec = (v: number | null | undefined) => (v === null || v === undefined ? "pending" : `${(v / 1000).toFixed(1)} s`);
const tok = (a: number | null | undefined, b: number | null | undefined) =>
  a === null || a === undefined ? "pending" : `${Math.round(a)} in / ${Math.round(b ?? 0)} out`;
const usd = (v: number | null | undefined) => (v === null || v === undefined ? "pending" : `$${v.toFixed(4)}`);

/** Only measured values: metric, the raw-log prompt, AEGIS. Every missing number reads "pending". */
export function evalRows(results: EvalResults | null): [string, string, string][] {
  const a = results?.aegis, b = results?.baseline;
  return [
    ["Top-1 accuracy", pct(b?.summary.top1), pct(a?.summary.top1)],
    ["Top-3 accuracy", pct(b?.summary.top3), pct(a?.summary.top3)],
    ["Median time to diagnosis", sec(b?.summary.medianMs), sec(a?.summary.medianMs)],
    ["Tokens per incident", tok(b?.summary.tokensInPerIncident, b?.summary.tokensOutPerIncident), tok(a?.summary.tokensInPerIncident, a?.summary.tokensOutPerIncident)],
    ["Cost per incident", usd(b?.costPerIncident), usd(a?.costPerIncident)],
    ["Citation validity", "n/a (no citations)", results?.aegis.citation ? `${pct(results.aegis.citation.rate)} (${results.aegis.citation.verified}/${results.aegis.citation.refs})` : "pending"],
  ];
}
