"use client";

import { LogoutButton } from "./LogoutButton";
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Logo } from "./Logo";
import { OrgSwitcher } from "./OrgSwitcher";
import { makeApi } from "@/lib/api";
import type { Org, OrgRef } from "@/lib/session";
import { EvalTable } from "./EvalTable";
import { EvidenceStorage } from "./EvidenceStorage";
import { EvidencePanel } from "./EvidencePanel";
import { CHECK_LABEL, SopPanel, type Check, type SopStep } from "./SopPanel";
import { ServiceMap, type ServiceMapData } from "./ServiceMap";
import type { EvalResults } from "@/lib/results";
import type { AuditEntry, GateState } from "@/lib/decisions";
import type { RecoveryReport } from "@/lib/recovery";

type Item = { id: string; kind: string; service: string; ts: string; text: string; value?: number };
type Ev = { id: string; service?: string; verified: boolean; reason?: string; item?: Item };
type Hyp = {
  title: string;
  service: string;
  confidence: "low" | "medium" | "high";
  rationale: string;
  evidence: Ev[];
  status: "confirmed-by-verifier" | "hypothesis" | "unsupported";
  check?: Check;
  figures?: string[]; // numbers in the text that the cited evidence does not contain
};
type Result = {
  investigationId?: string;
  mode: "gemini" | "gemini-adk" | "offline-heuristic" | "no-data" | "telemetry";
  model?: string;
  note?: string;
  retries?: number;
  toolCalls?: number;
  failed?: boolean;
  context?: { itemsIn: number; itemsSent: number; collapsed: number; dropped: number };
  redactions: number;
  tokensApprox: number;
  hypotheses: Hyp[];
  steps: { name: string; detail: string }[];
  latencyMs: number;
  telemetry: Item[];
  serviceMap?: ServiceMapData;
  sop?: SopStep[];
  reconsidered?: string | null;
  outcome?: "diagnosis" | "no-fault" | "insufficient"; // absent on results of the built-in rules without a backend
  outcomeReason?: string;
  analysis?: { observed: { service: string; signal: string; level: string; text: string }[] }; // investigations of stored telemetry
};
type IncidentMeta = { id: string; title: string; window: string; alerts: string[]; source: "fixture" | "collected" | "submitted" };
type Step = { name: string; detail: string };

const nav = ["Incidents", "Investigation", "Service map", "Evidence", "Approvals", "Evaluation"];

export function Workbench({ user = null, org = null, orgs = [] }: { user?: { email: string; name: string } | null; org?: Org | null; orgs?: OrgRef[] }) {
  const api = useMemo(() => makeApi(org?.id), [org?.id]);
  // Only hides what the server would refuse anyway. Without login there are no roles.
  const can = (permission: string) => !org || org.permissions.includes(permission);
  const [incidents, setIncidents] = useState<IncidentMeta[]>([]);
  const [geminiConfigured, setGemini] = useState(false);
  const [sel, setSel] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [picked, setPicked] = useState(0);
  const [gate, setGate] = useState<GateState>("no-diagnosis");
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [liveSteps, setLiveSteps] = useState<Step[]>([]);
  const [decisionErr, setDecisionErr] = useState("");
  const [correcting, setCorrecting] = useState(false);
  const [corr, setCorr] = useState({ service: "", cause: "" });
  const [afterText, setAfterText] = useState("");
  const [recovery, setRecovery] = useState<RecoveryReport | null>(null);
  const [recErr, setRecErr] = useState("");
  const [form, setForm] = useState({ title: "", alerts: "", telemetryText: "" });
  const [formMsg, setFormMsg] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const [evalRes, setEvalRes] = useState<EvalResults | null>(null);
  const [evalBusy, setEvalBusy] = useState(false);
  const [evalErr, setEvalErr] = useState("");
  const [stats, setStats] = useState<{ runs: number; model_runs: number; failed_runs: number; retries: number; avg_tokens_sent: number; avg_items_in: number; avg_items_sent: number; max_items_in: number; redacted_items?: number } | null>(null);

  const loadIncidentList = useCallback(async (select?: string) => {
    try {
      const d = await api.get("/api/investigate");
      setIncidents(d.incidents);
      setGemini(d.geminiConfigured);
      setSel((cur) => select ?? (cur || d.incidents[0]?.id) ?? "");
      setError("");
    } catch (e) {
      setError(`Could not load incidents. ${(e as Error).message}`);
    }
  }, [api]);

  useEffect(() => {
    loadIncidentList();
  }, [loadIncidentList]);

  const refreshAudit = useCallback(async (id: string) => {
    if (!id) return;
    try {
      const d = await api.get(`/api/decisions?incidentId=${encodeURIComponent(id)}`);
      setEntries(d.entries ?? []);
      setGate(d.state ?? "no-diagnosis");
    } catch (e) {
      // never keep another incident's decisions on screen
      setEntries([]);
      setGate("no-diagnosis");
      setDecisionErr(`Could not load the decision log. ${(e as Error).message}`);
    }
  }, [api]);

  useEffect(() => {
    refreshAudit(sel);
  }, [sel, refreshAudit]);

  useEffect(() => {
    api.get("/api/stats")
      .then((d) => setStats(d && typeof d.runs === "number" ? d : null))
      .catch(() => {});
  }, [result, api]);

  useEffect(() => {
    api.get("/api/evaluate")
      .then((d) => setEvalRes(d.results))
      .catch(() => {});
  }, [api]);

  async function runEval(fixtures = false) {
    setEvalBusy(true);
    setEvalErr("");
    try {
      setEvalRes((await api.send("POST", `/api/evaluate${fixtures ? "?fixtures=1" : ""}`)).results);
    } catch (e) {
      setEvalErr((e as Error).message);
    } finally {
      setEvalBusy(false);
    }
  }

  async function submitAlert(e: React.FormEvent) {
    e.preventDefault();
    setFormMsg("");
    try {
      const d = await api.send("POST", "/api/incidents", { title: form.title, alerts: form.alerts, telemetryText: form.telemetryText });
      await loadIncidentList(d.incident.id);
      setResult(null);
      setFormMsg(`Saved. ${d.parsedItems} telemetry line(s) parsed, ${d.skippedLines} skipped.${d.warning ? " " + d.warning : ""}`);
      setForm({ title: "", alerts: "", telemetryText: "" });
    } catch (err) {
      setFormMsg((err as Error).message);
    }
  }

  async function run() {
    if (!sel) return;
    setLoading(true);
    setError("");
    setResult(null);
    setLiveSteps([]);
    setPicked(0);
    setRecovery(null);
    setCorrecting(false);
    setDecisionErr("");
    try {
      const res = await fetch("/api/investigate?stream=1", {
        method: "POST",
        headers: { ...api.headers, "Content-Type": "application/json" },
        body: JSON.stringify({ incidentId: sel }),
      });
      if (res.status === 401) throw new Error("your session has ended: reload the page and sign in again");
      if (!res.ok || !res.body) {
        const d = await res.json().catch(() => null);
        throw new Error(d?.error || `the server answered ${res.status}`);
      }
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      let final: Result | null = null;
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let nl: number;
        while ((nl = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, nl).trim();
          buf = buf.slice(nl + 1);
          if (!line) continue;
          const msg = JSON.parse(line);
          if (msg.type === "step") setLiveSteps((st) => [...st, { name: msg.name, detail: msg.detail }]);
          else if (msg.type === "result") final = msg.result as Result;
          else if (msg.type === "error") throw new Error(msg.error);
        }
      }
      if (!final) throw new Error("stream ended without a result");
      setResult(final);
    } catch (e) {
      setError(`Investigation failed (${(e as Error).message}). Try again.`);
    } finally {
      setLoading(false);
      refreshAudit(sel);
    }
  }

  const hyp = result?.hypotheses[picked];
  const observed = result?.analysis?.observed ?? [];
  const incident = incidents.find((i) => i.id === sel);

  async function post(action: string, extra: Record<string, unknown> = {}) {
    setDecisionErr("");
    try {
      // The reply carries the new log and state, so nothing has to be loaded again.
      const d = await api.send("POST", "/api/decisions", { incidentId: sel, action, investigationId: result?.investigationId, hypothesisIndex: hyp ? picked : undefined, title: hyp?.title, ...extra });
      if (!Array.isArray(d.entries) || !d.state) await refreshAudit(sel);
      else { setEntries(d.entries); setGate(d.state); }
      return true;
    } catch (e) {
      await refreshAudit(sel);
      setDecisionErr((e as Error).message);
      return false;
    }
  }
  const sinceRun = entries.slice(entries.map((e) => e.action).lastIndexOf("investigation_run") + 1);
  const correction = [...sinceRun].reverse().find((e) => e.action === "correct")?.correction;
  // What a person decided, kept apart from what the verifier checked.
  const review = [...sinceRun].reverse().find((e) => e.action === "confirm" || e.action === "correct" || e.action === "reject");
  const reviewLabel = (i: number) =>
    review?.hypothesisIndex !== i ? "NOT REVIEWED BY A PERSON" : review.action === "confirm" ? "CONFIRMED BY A PERSON" : review.action === "correct" ? "CORRECTED BY A PERSON" : "REJECTED BY A PERSON";
  const locked = gate === "confirmed" || gate === "corrected" || gate === "approved" || gate === "blocked";
  const finalService = gate === "no-diagnosis" || gate === "rejected" ? hyp?.service : (correction?.service ?? hyp?.service);

  async function checkRecovery() {
    setRecErr("");
    setRecovery(null);
    try {
      setRecovery((await api.send("POST", "/api/recovery", { incidentId: sel, service: finalService, afterText })).report);
    } catch (e) {
      setRecErr((e as Error).message);
    }
    await refreshAudit(sel);
  }

  // A fixed template, not advice derived from the evidence. The service name can come from a correction typed by a person,
  // so only plain service names are put into the command.
  const dryRunText = !finalService
    ? ""
    : /^[a-z0-9][a-z0-9._-]*$/i.test(finalService)
      ? `kubectl rollout restart deploy/${finalService} --dry-run=server`
      : "No command template: the service name is not a plain deployment name.";

  return (
    <div className="surface-cream flex min-h-screen text-[#050505]">
      <a href="#main" className="sr-only z-50 rounded-full bg-[#050505] px-4 py-2 text-xs font-bold text-[#ece8dc] focus:not-sr-only focus:fixed focus:left-3 focus:top-3">Skip to the workbench</a>
      <aside className="hidden w-60 shrink-0 flex-col border-r border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] p-5 md:flex">
        <Link href="/" aria-label="Back to landing page"><Logo /></Link>
        <nav aria-label="Workbench" className="mt-10 space-y-1.5">
          {nav.map((n) => (
            <a
              key={n}
              href={`#${n.toLowerCase().replace(" ", "-")}`}
              className="block rounded-xl px-4 py-2.5 text-sm font-semibold text-[rgba(5,5,5,0.68)] transition hover:bg-[rgba(224,72,196,0.14)]"
            >
              {n}
            </a>
          ))}
        </nav>
        <div className="mt-auto space-y-2 text-xs text-[rgba(5,5,5,0.68)]">
          <p><span className={`badge ${geminiConfigured ? "" : "badge-ink"}`}>{geminiConfigured ? "GEMINI KEY SET" : "OFFLINE RULES"}</span></p>
          <p>Telemetry: {incident?.source === "collected" ? "collected run" : incident?.source === "submitted" ? "user-submitted" : "synthetic fixture"}</p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] px-5 py-3.5 md:px-8">
          <div className="flex flex-wrap items-center gap-3">
            <span className="badge badge-ink">WORKBENCH</span>
            <span className="badge">{incident?.source === "collected" ? "COLLECTED FROM OTEL DEMO" : incident?.source === "submitted" ? "USER-SUBMITTED" : "FIXTURE TELEMETRY"}</span>
            {loading && <span className="badge active-glow">INVESTIGATION RUNNING…</span>}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {user && <span className="hidden text-xs text-[rgba(5,5,5,0.68)] lg:inline" title={user.email}>Signed in as <strong>{user.name}</strong></span>}
            <Link href="/dashboard" className="btn-secondary !px-4 !py-2 text-xs">← Dashboard</Link>
            <OrgSwitcher org={org} orgs={orgs} />
            {user && <LogoutButton />}
          </div>
        </header>

        <main id="main" tabIndex={-1} className="grid flex-1 content-start gap-5 p-5 md:p-8 xl:grid-cols-3">
          <section id="incidents" className="panel p-6">
            <h2 className="panel-header font-display text-xl">Incident intake</h2>
            <label className="mt-4 block text-sm font-medium">
              Incident
              <select
                value={sel}
                onChange={(e) => { setSel(e.target.value); setResult(null); setLiveSteps([]); setRecovery(null); setDecisionErr(""); setError(""); }}
                className="mt-1.5 w-full rounded-2xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-4 py-3 text-sm outline-none focus:border-[#050505] focus:ring-2 focus:ring-[#e048c4]"
              >
                {incidents.map((i) => <option key={i.id} value={i.id}>{i.source === "collected" ? "[collected] " : i.source === "submitted" ? "[submitted] " : org ? "[sample] " : "[fixture] "}{i.title}</option>)}
              </select>
            </label>
            {incident && (
              <>
                <p className="font-mono-ui mt-4 text-[11px] tracking-[0.15em] text-[rgba(5,5,5,0.68)]">WINDOW {incident.window}</p>
                <ul className="mt-2 space-y-1.5 text-sm">
                  {incident.alerts.map((a) => <li key={a} className="flex gap-2"><span className="text-[#e048c4]">●</span>{a}</li>)}
                </ul>
              </>
            )}
            <button type="button" onClick={run} disabled={loading || !sel || !can("investigate")} className="btn-primary mt-5 text-sm disabled:opacity-60">
              {loading ? "Investigating…" : "Run Investigation"}
            </button>
            {geminiConfigured && (
              <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Running sends this incident&apos;s redacted alerts and telemetry to Google Gemini on a free tier, where inputs may be used by Google to improve its products.</p>
            )}
            {error && <p role="alert" className="mt-3 text-sm font-semibold">{error}</p>}
            {!can("investigate") && <p className="mt-4 text-sm">Your role ({org?.roleLabel}) can read incidents and their history, but not start an investigation.</p>}
            {can("incidents:submit") && <button type="button" onClick={() => setFormOpen((o) => !o)} aria-expanded={formOpen} className="btn-secondary !px-4 !py-2 mt-4 text-xs">
              {formOpen ? "Hide alert form" : "Submit your own alert"}
            </button>}
            {formOpen && (
              <form onSubmit={submitAlert} className="mt-3 space-y-3 text-sm">
                <label className="block font-medium">Title
                  <input required maxLength={120} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="mt-1 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2 outline-none focus:ring-2 focus:ring-[#e048c4]" />
                </label>
                <label className="block font-medium">Alerts (one per line)
                  <textarea required rows={3} value={form.alerts} onChange={(e) => setForm({ ...form, alerts: e.target.value })} className="mt-1 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2 outline-none focus:ring-2 focus:ring-[#e048c4]" />
                </label>
                <label className="block font-medium">Telemetry (optional)
                  <textarea rows={5} placeholder="10:02:14 [log] paymentservice: ERROR upstream timeout&#10;10:03 [metric] paymentservice: p95_latency_ms = 2890" value={form.telemetryText} onChange={(e) => setForm({ ...form, telemetryText: e.target.value })} className="font-mono-ui mt-1 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2 text-xs outline-none focus:ring-2 focus:ring-[#e048c4]" />
                </label>
                <p className="text-xs text-[rgba(5,5,5,0.68)]">Format: <code>[HH:MM:SS ][kind] service: text [= number]</code>, kind is log, metric, span or event. Secrets are redacted before analysis. What you save is stored in this demo's database, and when the model is used it is sent to Google Gemini on a free tier, where inputs may be used by Google to improve its products. Do not paste real, client or employer data.</p>
                <button type="submit" className="btn-primary !px-5 !py-2.5 text-sm">Save alert</button>
                {formMsg && <p role="status" className="text-xs font-semibold">{formMsg}</p>}
              </form>
            )}
          </section>

          <section id="investigation" className="panel p-6 xl:col-span-2">
            <h2 className="panel-header font-display text-xl">Investigation</h2>
            {!result && !loading && <p className="mt-3 text-sm text-[rgba(5,5,5,0.68)]">Run an investigation to see ranked hypotheses and their evidence.</p>}
            {loading && (
              <div className="mt-3 text-sm" aria-live="polite">
                <p>Investigating… steps appear as they complete.</p>
                <ol className="mt-3 flex flex-wrap gap-2 text-xs">
                  {liveSteps.map((st, i) => (
                    <li key={i} className="rounded-full border border-[rgba(5,5,5,0.15)] px-3 py-1" title={st.detail}>
                      <b>{i + 1}. {st.name}</b> <span className="text-[rgba(5,5,5,0.68)]">{st.detail}</span>
                    </li>
                  ))}
                  <li className="active-glow rounded-full border border-[#e048c4] px-3 py-1">working…</li>
                </ol>
              </div>
            )}
            {result && (
              <div className="mt-3">
                <div className="flex flex-wrap gap-2">
                  <span className="badge badge-ink">{result.mode === "gemini" ? `GEMINI · ${result.model}` : result.mode === "gemini-adk" ? `GEMINI + ADK AGENT · ${result.model}` : result.mode === "no-data" ? "NO DATA · NOT INVESTIGATED" : result.mode === "telemetry" ? "STORED TELEMETRY · FIXED RULES · NO MODEL" : "OFFLINE RULES · NO MODEL"}</span>
                  <span className="badge">{result.redactions} REDACTED</span>
                  <span className="badge">~{result.tokensApprox} TOKENS IN</span>
                  <span className="badge">{result.latencyMs} MS</span>
                  {result.toolCalls !== undefined && <span className="badge">{result.toolCalls} TOOL CALLS</span>}
                  {!!result.retries && <span className="badge">{result.retries} RETRIES</span>}
                  {result.failed && <span className="badge badge-ink">MODEL CALL FAILED</span>}
                  {result.context && <span className="badge">SENT {result.context.itemsSent}/{result.context.itemsIn} ITEMS</span>}
                </div>
                {result.note && <p className="mt-3 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm">{result.note}</p>}
                {(result.outcome === "no-fault" || result.outcome === "insufficient") && (
                  <div role="status" className="mt-3 rounded-2xl border border-[#050505] p-4">
                    <p className="font-display text-lg">{result.outcome === "no-fault" ? "No fault found in this data" : "Not enough evidence"}</p>
                    <p className="mt-1 text-sm">{result.outcomeReason}</p>
                    {result.hypotheses.length > 0 && <p className="mt-1 text-sm">The answers below are guesses of the model that the data does not support.</p>}
                  </div>
                )}
                <ol className="mt-4 flex flex-wrap gap-2 text-xs">
                  {result.steps.map((s, i) => (
                    <li key={i} className="rounded-full border border-[rgba(5,5,5,0.15)] px-3 py-1" title={s.detail}>
                      <b>{i + 1}. {s.name}</b> <span className="text-[rgba(5,5,5,0.68)]">{s.detail}</span>
                    </li>
                  ))}
                </ol>
                {result.mode === "telemetry" && <div className="mt-3"><EvidenceStorage api={api} tick={result.investigationId ?? ""} /></div>}
                <div className="mt-5 grid gap-3 md:grid-cols-3">
                  {result.hypotheses.map((h, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => setPicked(i)}
                      disabled={locked && picked !== i}
                      aria-pressed={picked === i}
                      className={`rounded-2xl border p-4 text-left transition disabled:opacity-50 ${picked === i ? "border-[#050505] bg-[#050505] text-[#ece8dc] active-glow" : "border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] hover:border-[#e048c4]"}`}
                    >
                      <span className="font-mono-ui text-[10px] tracking-[0.2em] opacity-70">#{i + 1} · {result.mode === "telemetry" ? "HYPOTHESIS · CONFIDENCE" : "SELF-RATED"} {h.confidence.toUpperCase()}</span>
                      <p className="mt-1.5 text-sm font-bold leading-snug">{h.title}</p>
                      <span className={`badge mt-2 ${picked === i ? "!bg-[#e048c4] !text-[#050505]" : ""}`}>
                        {h.status === "confirmed-by-verifier" ? "CITATIONS VERIFIED" : h.status === "hypothesis" ? "PARTLY CITED" : "UNSUPPORTED"}
                      </span>
                      {h.check && (
                        <span className={`badge mt-2 ${h.check.verdict === "fits" ? (picked === i ? "!bg-[#ece8dc] !text-[#050505]" : "badge-ink") : "!border-dashed !bg-transparent"} ${picked === i && h.check.verdict !== "fits" ? "!text-[#ece8dc]" : ""}`}>{CHECK_LABEL[h.check.verdict]}</span>
                      )}
                      <span className="mt-2 block text-[10px] font-bold tracking-[0.12em] opacity-80">{reviewLabel(i)}</span>
                    </button>
                  ))}
                </div>
                {hyp && <p className="mt-4 text-sm leading-relaxed">{hyp.rationale}</p>}
                {!!hyp?.figures?.length && <p role="note" className="mt-2 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm leading-relaxed"><b>Check the numbers:</b> {hyp.figures.join(" ")}</p>}
                {hyp?.check && <p className="mt-2 text-sm leading-relaxed"><b>Check:</b> {hyp.check.reason}</p>}
                {result.hypotheses.length > 0 && (
                  <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">&ldquo;Citations verified&rdquo; means each cited item exists and belongs to that service, not that the diagnosis or every number in the text is right. Confidence is the {result.mode.startsWith("gemini") ? "model" : "rule set"}&apos;s own rating and is not calibrated.</p>
                )}
                {result.sop && result.sop.length > 0 && <SopPanel steps={result.sop} reconsidered={result.reconsidered} />}
              </div>
            )}
          </section>

          <section id="service-map" aria-label="Service map" className="panel min-w-0 p-6 xl:col-span-3">
            <ServiceMap key={result ? `${sel}-${result.latencyMs}` : sel} map={result?.serviceMap} diagnosed={hyp?.service} items={result?.telemetry ?? []} hasResult={!!result} />
          </section>

          <section id="evidence" aria-label="Evidence" className="min-w-0 xl:col-span-2">
            <EvidencePanel
              key={result ? `${sel}-${picked}` : sel}
              items={result?.telemetry ?? []}
              citations={hyp?.evidence ?? []}
              sourceLabel={incident?.source === "collected" ? "COLLECTED RUN" : incident?.source === "submitted" ? "USER-SUBMITTED" : "SYNTHETIC FIXTURE"}
            />
          </section>

          <section id="approvals" className="panel p-6">
            <h2 className="panel-header font-display text-xl">Approval gate</h2>
            {!hyp && <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">{result ? "No root cause was named, so there is no diagnosis to confirm. If you know the cause, you can enter it yourself." : "Available after an investigation."}</p>}
            {observed.length > 0 && (
              <div className="mt-3 rounded-2xl border border-[rgba(5,5,5,0.09)] p-3">
                <p className="text-xs font-bold tracking-widest">WHAT WAS OBSERVED</p>
                <p className="mt-1 text-xs text-[rgba(5,5,5,0.68)]">Acknowledging says that you have seen a fault. It confirms no root cause and unlocks no action.</p>
                <ul className="mt-2 space-y-2 text-sm">
                  {observed.slice(0, 50).map((o, i) => {
                    const seen = sinceRun.some((e) => e.action === "acknowledge" && e.detail.startsWith(`Observed fault acknowledged: ${o.service} ${o.signal}: `));
                    return (
                      <li key={`${o.service}-${o.signal}`} className="flex flex-wrap items-center justify-between gap-2">
                        <span className="min-w-0 flex-1 break-words"><b>{o.service}</b> {o.text}</span>
                        {seen ? <span className="badge">ACKNOWLEDGED</span> : can("diagnosis:review") && <button type="button" onClick={() => post("acknowledge", { observedIndex: i })} aria-label={`Acknowledge ${o.signal} of ${o.service}`} className="btn-secondary !px-4 !py-2 text-xs">Acknowledge</button>}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            {(hyp || result) && (
              <div className="mt-3 space-y-4">
                <p className="text-sm">
                  Diagnosis: <b>{correction && (gate === "corrected" || gate === "approved" || gate === "blocked") ? `${correction.service}: ${correction.cause}` : hyp?.title ?? "none"}</b>
                  <span className="badge ml-2">{gate.toUpperCase().replace("-", " ")}</span>
                </p>
                {!can("remediation:approve") && <p className="rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm">Your role ({org?.roleLabel}) can read this, but not review the diagnosis or approve a fix.</p>}
                {can("diagnosis:review") && (gate === "no-diagnosis" || gate === "rejected") && (
                  <div className="flex flex-wrap gap-2">
                    {hyp && <button type="button" onClick={() => post("confirm")} className="btn-primary !px-5 !py-2.5 text-sm">Confirm Diagnosis</button>}
                    <button type="button" onClick={() => setCorrecting((c) => !c)} aria-expanded={correcting} className="btn-secondary !px-5 !py-2.5 text-sm">{hyp ? "Correct Diagnosis" : "Enter the cause yourself"}</button>
                    {hyp && <button type="button" onClick={() => post("reject")} className="btn-ink !px-5 !py-2.5 text-sm">Reject Hypothesis</button>}
                  </div>
                )}
                {correcting && (gate === "no-diagnosis" || gate === "rejected") && (
                  <form
                    className="space-y-2 text-sm"
                    onSubmit={async (e) => {
                      e.preventDefault();
                      if (await post("correct", { correction: corr })) setCorrecting(false);
                    }}
                  >
                    <input required aria-label="Correct service" placeholder="Actual service, e.g. cartservice" value={corr.service} onChange={(e) => setCorr({ ...corr, service: e.target.value })} className="w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2 outline-none focus:ring-2 focus:ring-[#e048c4]" />
                    <input required aria-label="Correct cause" placeholder="Actual cause" value={corr.cause} onChange={(e) => setCorr({ ...corr, cause: e.target.value })} className="w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2 outline-none focus:ring-2 focus:ring-[#e048c4]" />
                    <button type="submit" className="btn-primary !px-5 !py-2.5 text-sm">Save correction</button>
                  </form>
                )}
                {decisionErr && <p role="alert" className="text-sm font-semibold">{decisionErr}</p>}
                {(gate === "confirmed" || gate === "corrected" || gate === "approved" || gate === "blocked") && (
                  <div className="rounded-2xl border border-[rgba(5,5,5,0.09)] p-3">
                    <p className="text-xs font-bold tracking-widest">DRY-RUN PREVIEW (changes nothing)</p>
                    <pre className="telemetry-viewer mt-2 overflow-x-auto whitespace-pre-wrap p-3 text-[12px]">{dryRunText}</pre>
                    {can("remediation:approve") && (gate === "confirmed" || gate === "corrected") && (
                      <div className="mt-3 flex flex-wrap gap-2">
                        <button type="button" onClick={() => post("approve")} className="btn-primary !px-5 !py-2.5 text-sm">Approve Dry-Run</button>
                        <button type="button" onClick={() => post("block")} className="btn-ink !px-5 !py-2.5 text-sm">Block Unsafe Action</button>
                      </div>
                    )}
                    {gate === "approved" && <p className="mt-3 text-sm">Approved as a dry run and recorded on the server. Nothing was executed: this workbench has no cluster credentials.</p>}
                    {gate === "blocked" && <p className="mt-3 text-sm font-semibold">Blocked and recorded. No action taken.</p>}
                  </div>
                )}
                {can("remediation:approve") && gate === "approved" && (
                  <div className="rounded-2xl border border-[rgba(5,5,5,0.09)] p-3 text-sm">
                    <p className="text-xs font-bold tracking-widest">RECOVERY CHECK</p>
                    <p className="mt-1 text-xs text-[rgba(5,5,5,0.68)]">After you apply the change yourself, paste telemetry from a later window for <b>{finalService}</b>. AEGIS compares error logs and latency with the earlier window.</p>
                    <textarea aria-label="Post-change telemetry" rows={3} value={afterText} onChange={(e) => setAfterText(e.target.value)} placeholder="10:20:00 [span] paymentservice: payment.Charge = 90" className="font-mono-ui mt-2 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2 text-xs outline-none focus:ring-2 focus:ring-[#e048c4]" />
                    <button type="button" onClick={checkRecovery} className="btn-primary mt-2 !px-5 !py-2.5 text-sm">Check recovery</button>
                    {recErr && <p role="alert" className="mt-2 font-semibold">{recErr}</p>}
                    {recovery && (
                      <p className="mt-2" role="status">
                        <span className="badge badge-ink">{recovery.verdict.toUpperCase()}</span> {recovery.reason} Before: {recovery.before.errorLogs} error logs, peak {recovery.before.maxLatencyMs ?? "n/a"} ms. After: {recovery.after.errorLogs} error logs, peak {recovery.after.maxLatencyMs ?? "n/a"} ms.
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}
          </section>

          <section id="evaluation" className="panel p-6 xl:col-span-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="panel-header font-display text-xl">Evaluation vs. raw-log baseline</h2>
              <div className="flex flex-wrap gap-2">
                <button type="button" onClick={() => runEval()} disabled={evalBusy} className="btn-primary !px-5 !py-2.5 text-sm disabled:opacity-60">
                  {evalBusy ? "Evaluating…" : "Run Evaluation"}
                </button>
                <button type="button" onClick={() => runEval(true)} disabled={evalBusy} className="btn-secondary !px-5 !py-2.5 text-sm disabled:opacity-60" title="Synthetic fixtures only: a smoke test, not evidence of accuracy">
                  Smoke test on fixtures
                </button>
              </div>
            </div>
            <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">Scores harness-collected incidents with known ground truth. The fixture smoke test is synthetic and labelled as such in the results.</p>
            {evalErr && <p role="alert" className="mt-2 text-sm font-semibold">{evalErr}</p>}
            {stats && (
              <p className="font-mono-ui mt-3 text-xs" data-testid="run-stats">
                RUN STATS ({org ? "your company" : "all stored investigations"}): {stats.runs} runs · {stats.model_runs} with a model · {stats.failed_runs} model failures · {stats.retries} retries · avg {stats.avg_items_sent}/{stats.avg_items_in} items sent · ~{stats.avg_tokens_sent} tokens in{stats.redacted_items !== undefined && <> · {stats.redacted_items} items redacted</>}
              </p>
            )}
            <EvalTable results={evalRes} className="mt-4" />
            {evalRes && evalRes.rows.length > 0 && (
              <div className="mt-4 overflow-x-auto">
                <table className="font-mono-ui w-full text-left text-xs">
                  <thead className="uppercase tracking-wider opacity-60">
                    <tr><th scope="col" className="p-2">Case</th><th scope="col" className="p-2">AEGIS</th><th scope="col" className="p-2">Baseline</th></tr>
                  </thead>
                  <tbody className="[&_tr]:border-t [&_tr]:border-[rgba(5,5,5,0.09)]">
                    {evalRes.rows.map((r) => (
                      <tr key={r.case}>
                        <td className="p-2">{r.case}</td>
                        <td className="p-2">{r.aegisRank ? `rank ${r.aegisRank}` : r.aegisFailure ? "miss (model failed)" : "miss"}</td>
                        <td className="p-2">{r.baselineRan ? (r.baselineRank ? `rank ${r.baselineRank}` : "miss") : r.baselineError ? "error" : "not run"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="panel p-6 xl:col-span-3">
            <h2 className="panel-header font-display text-xl">Audit log <span className="text-sm font-normal">(server-recorded)</span></h2>
            {entries.length > 0 && (
              <p className="mt-2 text-xs">
                Download for this incident:{" "}
                <a className="font-semibold underline" href={`/api/audit/export?incidentId=${encodeURIComponent(sel)}&format=csv${org ? `&org=${org.id}` : ""}`}>CSV</a>{" · "}
                <a className="font-semibold underline" href={`/api/audit/export?incidentId=${encodeURIComponent(sel)}${org ? `&org=${org.id}` : ""}`}>JSON</a>
              </p>
            )}
            {/* The approval panel shows this error only once there is a result, so show it here before then. */}
            {!hyp && decisionErr && <p role="alert" className="mt-2 text-sm font-semibold">{decisionErr}</p>}
            {entries.length === 0 ? (
              <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">Runs and decisions for the selected incident are stored on the server and listed here.</p>
            ) : (
              <ul className="font-mono-ui mt-3 space-y-1 text-xs">
                {[...entries].reverse().map((a) => <li key={a.id}><span className="opacity-60">{new Date(a.at).toLocaleTimeString()}</span> [{a.action}] {a.detail} <span className="opacity-60">by {a.actor}</span></li>)}
              </ul>
            )}
          </section>
        </main>
      </div>
    </div>
  );
}
