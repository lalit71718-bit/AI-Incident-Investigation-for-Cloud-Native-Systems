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

// Shows only measured values; every missing number reads "pending".
export function EvalTable({ results, className = "" }: { results: EvalResults | null; className?: string }) {
  const a = results?.aegis;
  const rows = evalRows(results);
  return (
    <div className={className}>
      <div className="overflow-hidden rounded-2xl border border-[rgba(5,5,5,0.09)]">
        <table className="font-mono-ui w-full text-left text-sm">
          <thead className="bg-black/5 text-xs uppercase">
            <tr>
              <th scope="col" className="p-3">Metric</th>
              <th scope="col" className="p-3">Raw-log prompt</th>
              <th scope="col" className="p-3">AEGIS{a ? ` (${a.mode === "gemini" ? "Gemini" : "offline rules"})` : ""}</th>
            </tr>
          </thead>
          <tbody className="[&_td]:p-3 [&_tr]:border-t [&_tr]:border-[rgba(5,5,5,0.09)]">
            {rows.map(([m, x, y]) => (
              <tr key={m}><td>{m}</td><td>{x}</td><td>{y}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">
        {results
          ? `Measured on ${results.scored} incident(s), ${new Date(results.at).toLocaleString()}${results.model ? `, model ${results.model}` : ""}.`
          : "No evaluation has been run yet; values stay pending until the script has produced them."}
      </p>
      {results?.notRun && results.notRun.length > 0 && (
        <p className="mt-1 text-xs text-[rgba(5,5,5,0.68)]">• Not evaluated (no collected run): {results.notRun.map((n) => n.faultId).join(", ")}</p>
      )}
      {results?.notes.map((n) => (
        <p key={n} className="mt-1 text-xs text-[rgba(5,5,5,0.68)]">• {n}</p>
      ))}
    </div>
  );
}
