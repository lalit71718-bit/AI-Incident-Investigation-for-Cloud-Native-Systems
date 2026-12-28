"use client";

import { useEffect, useState } from "react";
import type { EvalResults } from "@/lib/results";
import { evalRows } from "../EvalTable";
import { useWorkbench } from "./state";
import { Card, Figures, Table } from "./ui";

type Stats = { runs: number; model_runs: number; failed_runs: number; retries: number; avg_tokens_sent: number; avg_items_in: number; avg_items_sent: number; max_items_in: number; redacted_items?: number };

/** How good AEGIS is, not about one incident: known faults, once with AEGIS and once with the raw logs in one prompt. */
export function EvaluationPage() {
  const { api, org } = useWorkbench();
  const [results, setResults] = useState<EvalResults | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [stats, setStats] = useState<Stats | null>(null);
  useEffect(() => {
    let live = true;
    api.get("/api/evaluate").then((d) => { if (live) setResults(d.results); }, () => {});
    api.get("/api/stats").then((d) => { if (live) setStats(d && typeof d.runs === "number" ? d : null); }, () => {});
    return () => { live = false; };
  }, [api]);
  async function run(fixtures = false) {
    setBusy(true);
    setError("");
    try {
      setResults((await api.send("POST", `/api/evaluate${fixtures ? "?fixtures=1" : ""}`)).results);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const model = results?.aegis.mode === "gemini" ? "Gemini" : "offline rules";
  return (
    <div id="evaluation" className="grid gap-4">
      <Card title="AEGIS against the raw logs" note="Collected incidents with a known cause are solved twice: by AEGIS, and by the same AI model with only the raw logs pasted in. The smoke test uses made-up samples, so it says nothing about accuracy." flush
        action={<div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => run()} disabled={busy} className="btn-primary !min-h-10 !px-4 !py-2 text-sm">{busy ? "Evaluating…" : "Run Evaluation"}</button>
          <button type="button" onClick={() => run(true)} disabled={busy} className="btn-secondary !min-h-10 !px-4 !py-2 text-sm" title="Synthetic fixtures only: a smoke test, not evidence of accuracy">Smoke test on fixtures</button>
        </div>}>
        {error && <p role="alert" className="px-5 py-4 text-[15px] font-semibold md:px-6">{error}</p>}
        {!results ? <p className="px-5 py-6 text-[15px] leading-relaxed text-ui-ink2 md:px-6">No evaluation has been run on this server yet. Numbers appear only after it has produced them. The measured quality of the investigation of stored telemetry is on the dashboard, under &ldquo;Platform confidence&rdquo;.</p> : <>
          <Table label="Evaluation" head={["What is measured", `AEGIS (${model})`, "Raw logs in one prompt"]} min="36rem">
            {evalRows(results).map(([name, raw, aegis]) => <tr key={name}><th scope="row">{name}</th><td className="figure font-semibold">{aegis}</td><td className="figure text-ui-ink2">{raw}</td></tr>)}
          </Table>
          <p className="border-t border-ui-line px-5 py-4 text-sm leading-relaxed text-ui-ink2 md:px-6">Measured on {results.scored} incident(s), {new Date(results.at).toLocaleString()}{results.model && `, model ${results.model}`}.{!!results.notRun?.length && ` Not evaluated, because no run was collected: ${results.notRun.map((n) => n.faultId).join(", ")}.`}{results.notes.map((n) => <span key={n} className="mt-1 block">{n}</span>)}</p>
        </>}
      </Card>
      {!!results?.rows.length && (
        <Card title="Every case" note="Rank 1 means that the first answer was right." flush>
          <Table label="Every case" head={["Case", "AEGIS", "Raw logs"]} min="30rem">
            {results.rows.map((r) => <tr key={r.case}><th scope="row">{r.case}</th><td>{r.aegisRank ? `Rank ${r.aegisRank}` : r.aegisFailure ? "Missed (model failed)" : "Missed"}</td><td className="text-ui-ink2">{r.baselineRan ? (r.baselineRank ? `Rank ${r.baselineRank}` : "Missed") : r.baselineError ? "Error" : "Not run"}</td></tr>)}
          </Table>
        </Card>
      )}
      {stats && <section aria-label="Investigations so far" data-testid="run-stats">
        <h2 className="mb-3 mt-4 text-[17px] font-semibold">{org ? "Investigations of your company so far" : "All stored investigations so far"}</h2>
        <Figures rows={[
          { name: "Investigations", value: stats.runs.toLocaleString("en"), text: `${stats.model_runs} of them with an AI model` },
          { name: "Model failures", value: stats.failed_runs.toLocaleString("en"), text: `${stats.retries} repeated requests` },
          { name: "Sent to a model", value: `${stats.avg_items_sent} of ${stats.avg_items_in}`, text: "records for one incident, on average" },
          { name: "Tokens for one incident", value: `~${stats.avg_tokens_sent.toLocaleString("en")}`, text: stats.redacted_items !== undefined ? `${stats.redacted_items} records with hidden secrets` : "on average" },
        ]} />
      </section>}
    </div>
  );
}
