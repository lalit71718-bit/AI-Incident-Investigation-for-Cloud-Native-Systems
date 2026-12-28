"use client";

import { LogoutButton } from "./LogoutButton";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import { IncidentOverview, type Incident } from "./IncidentOverview";
import { ImpactList, IncidentTimeline } from "./IncidentTimeline";
import { IntakeForm } from "./IntakeForm";
import { RelatedIncidents } from "./RelatedIncidents";
import { Remediation } from "./Remediation";
import { RootCauses, WhatIsKnown } from "./RootCauses";
import { Cite, EvidenceProvider, SavedEvidence } from "./SavedEvidence";
import { SecondOpinion } from "./SecondOpinion";
import { WhatChanged } from "./WhatChanged";
import { behind, mapOf, utc, type RunInfo, type SavedRun } from "@/lib/workbenchView";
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
type Step = { name: string; detail: string };

const nav = ["Incidents", "Overview", "Investigation", "Approvals", "Remediation", "Service map", "Timeline", "Evidence", "Related", "Evaluation"];
const TELEMETRY_ONLY = new Set(["Remediation", "Timeline", "Related"]);

/** A saved run in the form of every other result, so that the page needs no second way to show it. */
function resultOf(d: SavedRun): Result | null {
  const r = d.snapshot?.content?.result;
  return r ? { ...(r as unknown as Pick<Result, "hypotheses" | "steps" | "outcome" | "outcomeReason" | "analysis">), investigationId: d.run.id, mode: "telemetry", note: d.run.note ?? undefined, redactions: 0, tokensApprox: 0, latencyMs: d.run.latencyMs, telemetry: [] } : null;
}

/** A saved run of a reported incident (pasted lines, an alert or a live check). */
function reported(d: SavedRun): Result {
  return { investigationId: d.run.id, mode: d.run.mode as Result["mode"], model: d.run.model ?? undefined, note: d.run.note ?? undefined, failed: d.run.failed, outcome: (d.run.outcome ?? undefined) as Result["outcome"], redactions: 0, tokensApprox: 0, latencyMs: d.run.latencyMs, steps: d.run.steps ?? [], hypotheses: (d.run.hypotheses ?? []) as Hyp[], telemetry: (d.telemetry ?? []) as Item[] };
}

export function Workbench({ user = null, org = null, orgs = [], start }: { user?: { email: string; name: string } | null; org?: Org | null; orgs?: OrgRef[]; start?: string }) {
  const api = useMemo(() => makeApi(org?.id), [org?.id]);
  // Only hides what the server would refuse anyway. Without login there are no roles.
  const can = (permission: string) => !org || org.permissions.includes(permission);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [geminiConfigured, setGemini] = useState(false);
  const [sel, setSel] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [choice, setPicked] = useState(0);
  const [backend, setBackend] = useState(false);
  const [runs, setRuns] = useState<RunInfo[] | null>(null);
  const [saved, setSaved] = useState<SavedRun | null>(null);
  const [opening, setOpening] = useState(false);
  const wanted = useRef(""); // the incident on the page; answers about another one that arrive late are thrown away
  const [gate, setGate] = useState<GateState>("no-diagnosis");
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [liveSteps, setLiveSteps] = useState<Step[]>([]);
  const [decisionErr, setDecisionErr] = useState("");
  const [correcting, setCorrecting] = useState(false);
  const [corr, setCorr] = useState({ service: "", cause: "" });
  const [afterText, setAfterText] = useState("");
  const [recovery, setRecovery] = useState<RecoveryReport | null>(null);
  const [recErr, setRecErr] = useState("");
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
      setBackend(d.backend === "fastapi");
      const linked = d.incidents.some((i: Incident) => i.id === start) ? start : undefined;
      setSel((cur) => select ?? (cur || linked || d.incidents[0]?.id) ?? "");
      setError(start && !linked ? "The incident of this link is not in this company. If you belong to another company, choose it at the top of the page." : "");
    } catch (e) {
      setError(`Could not load incidents. ${(e as Error).message}`);
    }
  }, [api, start]);

  useEffect(() => {
    loadIncidentList();
  }, [loadIncidentList]);

  const refreshAudit = useCallback(async (id: string) => {
    if (!id) return;
    try {
      const d = await api.get(`/api/decisions?incidentId=${encodeURIComponent(id)}`);
      if (wanted.current !== id) return;
      setEntries(d.entries ?? []);
      setGate(d.state ?? "no-diagnosis");
    } catch (e) {
      if (wanted.current !== id) return;
      // never keep another incident's decisions on screen
      setEntries([]);
      setGate("no-diagnosis");
      setDecisionErr(`Could not load the decision log. ${(e as Error).message}`);
    }
  }, [api]);

  /** The history of an incident, and one saved run of stored telemetry: the given one, or the newest. */
  const loadRuns = useCallback(async (id: string, runId?: string) => {
    setOpening(true);
    try {
      const base = `/api/incidents/${encodeURIComponent(id)}/runs`;
      const all: RunInfo[] = (await api.get(base)).runs;
      if (wanted.current !== id) return;
      setRuns(all);
      const pick = runId ?? all.find((r) => r.snapshotSha256)?.id;
      const d: SavedRun | null = pick ? await api.get(`${base}/${pick}`) : null;
      if (wanted.current !== id) return;
      setSaved(d);
      if (d) setResult(resultOf(d));
      else if (all[0]) {
        const last: SavedRun = await api.get(`${base}/${all[0].id}`);
        if (wanted.current !== id) return;
        if (last.telemetry) setResult((cur) => cur ?? reported(last)); // a result that just arrived knows more
      }
      setPicked(0);
    } catch (e) {
      if (wanted.current === id) setError(`Could not load the investigations. ${(e as Error).message}`);
    } finally {
      if (wanted.current === id) setOpening(false);
    }
  }, [api]);

  useEffect(() => {
    wanted.current = sel;
    refreshAudit(sel);
    if (sel && backend) loadRuns(sel);
  }, [sel, backend, refreshAudit, loadRuns]);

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

  function select(id: string) {
    if (id === sel) return;
    setSel(id); setResult(null); setRuns(null); setSaved(null); setLiveSteps([]); setRecovery(null); setCorrecting(false); setDecisionErr(""); setError("");
  }

  async function takeIt() {
    const id = sel;
    try {
      const { ack } = await api.send("POST", `/api/incidents/${encodeURIComponent(id)}/ack`);
      setIncidents((all) => all.map((i) => (i.id === id ? { ...i, ack } : i)));
      refreshAudit(id);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function run() {
    if (!sel) return;
    const id = sel, stored = !!incident?.scope;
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
        if (d?.code) throw Object.assign(new Error(d.error), { refused: true }); // the server says what to do, so "try again" would be wrong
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
          if (msg.type === "step" && wanted.current === id) setLiveSteps((st) => [...st, { name: msg.name, detail: msg.detail }]);
          else if (msg.type === "result") final = msg.result as Result;
          else if (msg.type === "error") throw new Error(msg.error);
        }
      }
      if (!final) throw new Error("stream ended without a result");
      if (wanted.current === id && !stored) setResult(final); // stored telemetry is shown from the saved evidence, loaded below
    } catch (e) {
      if (wanted.current === id) setError((e as { refused?: boolean }).refused ? (e as Error).message : `Investigation failed (${(e as Error).message}). Try again.`);
    } finally {
      setLoading(false);
      if (wanted.current === id) {
        refreshAudit(id);
        if (backend) await loadRuns(id);
      }
    }
  }

  const incident = incidents.find((i) => i.id === sel);
  const sinceRun = entries.slice(entries.map((e) => e.action).lastIndexOf("investigation_run") + 1);
  // What a person decided, kept apart from what the verifier checked.
  const review = [...sinceRun].reverse().find((e) => e.action === "confirm" || e.action === "correct" || e.action === "reject");
  const locked = gate === "confirmed" || gate === "corrected" || gate === "approved" || gate === "blocked";
  const picked = locked && review?.hypothesisIndex != null && result?.hypotheses[review.hypothesisIndex] ? review.hypothesisIndex : choice;
  const hyp = result?.hypotheses[picked];
  const observed = result?.analysis?.observed ?? [];
  const shot = result && saved && result.investigationId === saved.run.id ? saved.snapshot?.content ?? null : null;
  const analysis = shot?.result.analysis;
  const old = !!saved && !!runs?.length && saved.run.id !== runs[0].id; // an earlier run is only read: decisions belong to the newest one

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
      // Somebody else may have investigated again. The history shows it; the run on the page stays until the person changes it.
      if (incident?.scope && (e as { status?: number }).status === 409) api.get(`/api/incidents/${encodeURIComponent(sel)}/runs`).then((d) => { if (wanted.current === sel) setRuns(d.runs); }, () => {});
      setDecisionErr((e as Error).message);
      return false;
    }
  }
  const correction = [...sinceRun].reverse().find((e) => e.action === "correct")?.correction;
  const reviewLabel = (i: number) =>
    old ? "EARLIER INVESTIGATION" : review?.hypothesisIndex !== i ? "NOT REVIEWED BY A PERSON" : review.action === "confirm" ? "CONFIRMED BY A PERSON" : review.action === "correct" ? "CORRECTED BY A PERSON" : "REJECTED BY A PERSON";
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
          {nav.filter((n) => incident?.scope || !TELEMETRY_ONLY.has(n)).map((n) => (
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
          <p>Telemetry: {incident?.scope ? `stored, ${incident.scope.source}` : incident?.source === "collected" ? "collected run" : incident?.source === "submitted" ? "user-submitted" : "synthetic fixture"}</p>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] px-5 py-3.5 md:px-8">
          <div className="flex flex-wrap items-center gap-3">
            <span className="badge badge-ink">WORKBENCH</span>
            <span className="badge">{incident?.scope ? `STORED TELEMETRY · ${incident.scope.source.toUpperCase()}` : incident?.source === "collected" ? "COLLECTED FROM OTEL DEMO" : incident?.source === "submitted" ? "USER-SUBMITTED" : "FIXTURE TELEMETRY"}</span>
            {loading && <span className="badge active-glow">INVESTIGATION RUNNING…</span>}
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {user && <span className="hidden text-xs text-[rgba(5,5,5,0.68)] lg:inline" title={user.email}>Signed in as <strong>{user.name}</strong></span>}
            <Link href="/dashboard" className="btn-secondary !px-4 !py-2 text-xs">← Dashboard</Link>
            <OrgSwitcher org={org} orgs={orgs} />
            {user && <LogoutButton />}
          </div>
        </header>
        <nav aria-label="Sections" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] px-3 py-2 md:hidden">
          {nav.filter((n) => incident?.scope || !TELEMETRY_ONLY.has(n)).map((n) => <a key={n} href={`#${n.toLowerCase().replace(" ", "-")}`} className="shrink-0 rounded-full px-3 py-1.5 text-xs font-semibold">{n}</a>)}
        </nav>

        <EvidenceProvider api={api} incidentId={sel} saved={saved}>
        <main id="main" tabIndex={-1} className="grid min-w-0 flex-1 grid-cols-1 break-words content-start gap-5 p-5 md:p-8 xl:grid-cols-3">
          <section id="incidents" className="panel min-w-0 p-6">
            <h2 className="panel-header font-display text-xl">Incident intake</h2>
            <label className="mt-4 block text-sm font-medium">
              Incident
              <select
                value={sel}
                onChange={(e) => select(e.target.value)}
                disabled={loading}
                className="mt-1.5 w-full rounded-2xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-4 py-3 text-sm outline-none focus:border-[#050505] focus:ring-2 focus:ring-[#e048c4] disabled:opacity-60"
              >
                {incidents.map((i) => <option key={i.id} value={i.id}>{i.source === "collected" ? "[collected] " : i.scope ? "[telemetry] " : i.source === "submitted" ? "[submitted] " : org ? "[sample] " : "[fixture] "}{i.title}</option>)}
              </select>
            </label>
            {incident && (
              <>
                <p className="font-mono-ui mt-4 text-[11px] tracking-[0.15em] text-[rgba(5,5,5,0.68)]">WINDOW {incident.window}</p>
                <ul className="mt-2 space-y-1.5 text-sm">
                  {incident.alerts.map((a) => <li key={a} className="flex gap-2"><span aria-hidden="true" className="text-[#e048c4]">●</span>{a}</li>)}
                </ul>
              </>
            )}
            <button type="button" onClick={run} disabled={loading || !sel || !can("investigate")} className="btn-primary mt-5 text-sm disabled:opacity-60">
              {loading ? "Investigating…" : "Run Investigation"}
            </button>
            {incident?.scope ? <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Stored telemetry is investigated with fixed rules. Nothing is sent to an AI model unless somebody asks Gemini for a second opinion afterwards.</p> : geminiConfigured && (
              <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Running sends this incident&apos;s redacted alerts and telemetry to Google Gemini on a free tier, where inputs may be used by Google to improve its products.</p>
            )}
            {error && <p role="alert" className="mt-3 text-sm font-semibold">{error}</p>}
            {incident?.scope && <div className="mt-3"><EvidenceStorage api={api} tick={`${sel}-${runs?.[0]?.id ?? ""}-${error}`} /></div>}
            {!can("investigate") && <p className="mt-4 text-sm">Your role ({org?.roleLabel}) can read incidents and their history, but not start an investigation.</p>}
            {can("incidents:submit") && <button type="button" onClick={() => setFormOpen((o) => !o)} aria-expanded={formOpen} className="btn-secondary !px-4 !py-2 mt-4 text-xs">
              {formOpen ? "Hide alert form" : "Submit your own alert"}
            </button>}
            {formOpen && <IntakeForm key={String(backend)} api={api} stored={backend} onSaved={async (id) => { select(id); await loadIncidentList(id); }} />}
          </section>

          <section id="overview" aria-label="Overview" className="panel min-w-0 p-6 xl:col-span-2">
            {incident ? <IncidentOverview incident={incident} company={org?.name ?? null} runs={runs} saved={saved} gate={gate} entries={entries} pasted={result && !incident.scope ? result.telemetry.length : null} busy={loading || opening} onRun={(id) => loadRuns(sel, id)} onIt={backend && incident.source === "submitted" && can("investigate") ? takeIt : undefined} /> : <p className="text-sm">{error ? "No incident is loaded." : "Loading…"}</p>}
          </section>

          <section id="investigation" className="panel min-w-0 p-6 xl:col-span-2">
            <h2 className="panel-header font-display text-xl">Investigation</h2>
            {!result && !loading && <p className="mt-3 text-sm text-[rgba(5,5,5,0.68)]">{opening ? "Loading the newest investigation…" : saved ? "" : "Run an investigation to see ranked hypotheses and their evidence."}</p>}
            {!loading && saved && !shot && <p role="alert" className="mt-3 text-sm font-semibold">{saved.snapshot ? "The checksum of the saved evidence is wrong, so this result is not shown. Run the investigation again." : "This investigation has no saved evidence."}</p>}
            {!loading && old && (
              <div role="status" className="mt-3 rounded-2xl border border-[#050505] p-3 text-sm">
                <b>You are looking at an earlier investigation</b> of {utc(saved!.run.at)}. Decisions are made about the newest one only.{" "}
                <button type="button" onClick={() => loadRuns(sel)} className="font-semibold underline">Show the newest</button>
                {saved!.run.decisions.length > 0 && <ul className="mt-2 list-disc pl-5">{saved!.run.decisions.map((d) => <li key={d.at}>{d.detail} <span className="text-[rgba(5,5,5,0.68)]">{d.actor}, {utc(d.at)}</span></li>)}</ul>}
              </div>
            )}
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
                  {!shot && <span className="badge">{result.redactions} REDACTED</span>}
                  {!shot && <span className="badge">~{result.tokensApprox} TOKENS IN</span>}
                  <span className="badge">{result.latencyMs} MS</span>
                  {result.toolCalls !== undefined && <span className="badge">{result.toolCalls} TOOL CALLS</span>}
                  {!!result.retries && <span className="badge">{result.retries} RETRIES</span>}
                  {result.failed && <span className="badge badge-ink">MODEL CALL FAILED</span>}
                  {result.context && <span className="badge">SENT {result.context.itemsSent}/{result.context.itemsIn} ITEMS</span>}
                </div>
                {shot && saved && <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Investigation of {utc(saved.run.at)}. Every small label such as R1 opens the saved evidence behind the sentence.</p>}
                {result.note && <p className="mt-3 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm">{result.note}</p>}
                {analysis && <WhatIsKnown a={analysis} gate={old ? "no-diagnosis" : gate} since={old ? null : sinceRun} />}
                {shot && <WhatChanged releases={shot.releases ?? []} start={shot.scope.windows.incident.start} />}
                {!shot && (result.outcome === "no-fault" || result.outcome === "insufficient") && (
                  <div role="status" className="mt-3 rounded-2xl border border-[#050505] p-4">
                    <p className="font-display text-lg">{result.outcome === "no-fault" ? "No fault found in this data" : "Not enough evidence"}</p>
                    <p className="mt-1 text-sm">{result.outcomeReason}</p>
                    {result.hypotheses.length > 0 && <p className="mt-1 text-sm">The answers below are guesses of the model that the data does not support.</p>}
                  </div>
                )}
                {!shot && <ol className="mt-4 flex flex-wrap gap-2 text-xs">
                  {result.steps.map((s, i) => (
                    <li key={i} className="rounded-full border border-[rgba(5,5,5,0.15)] px-3 py-1" title={s.detail}>
                      <b>{i + 1}. {s.name}</b> <span className="text-[rgba(5,5,5,0.68)]">{s.detail}</span>
                    </li>
                  ))}
                </ol>}
                <div className="mt-5 grid gap-3 md:grid-cols-3">
                  {result.hypotheses.map((h, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => setPicked(i)}
                      disabled={!old && locked && picked !== i}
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
                {hyp && !shot && <p className="mt-4 text-sm leading-relaxed">{hyp.rationale}</p>}
                {!!hyp?.figures?.length && <p role="note" className="mt-2 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm leading-relaxed"><b>Check the numbers:</b> {hyp.figures.join(" ")}</p>}
                {hyp?.check && <p className="mt-2 text-sm leading-relaxed"><b>Check:</b> {hyp.check.reason}</p>}
                {result.hypotheses.length > 0 && (
                  <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">&ldquo;Citations verified&rdquo; means each cited item exists and belongs to that service, not that the diagnosis or every number in the text is right. Confidence is the {result.mode.startsWith("gemini") ? "model" : "rule set"}&apos;s own rating and is not calibrated.</p>
                )}
                {analysis && <RootCauses a={analysis} focus={hyp?.service} />}
                {analysis && saved && <SecondOpinion key={saved.run.id} api={api} incidentId={sel} saved={saved} canAsk={can("investigate")}
                  onAnswer={(runId, o) => { setSaved((s) => (s?.run.id === runId ? { ...s, opinions: [o, ...(s.opinions ?? [])] } : s)); if (wanted.current === sel) refreshAudit(sel); }}
                  onUse={!old && can("diagnosis:review") && (gate === "no-diagnosis" || gate === "rejected") ? (service, cause) => { setCorr({ service, cause }); setCorrecting(true); document.getElementById("approvals")?.scrollIntoView({ block: "start" }); } : undefined} />}
                {shot && <details className="mt-6 text-sm"><summary className="cursor-pointer font-semibold">What AEGIS did, step by step ({result.steps.length})</summary><ol className="mt-2 list-decimal space-y-1 pl-5 text-xs">{result.steps.map((st, i) => <li key={i}><b>{st.name}:</b> {st.detail} <Cite ids={(st as { evidence?: string[] }).evidence ?? []} /></li>)}</ol></details>}
                {result.sop && result.sop.length > 0 && <SopPanel steps={result.sop} reconsidered={result.reconsidered} />}
              </div>
            )}
          </section>

          <section id="approvals" className="panel min-w-0 self-start p-6">
            <h2 className="panel-header font-display text-xl">Approval gate</h2>
            {old && <p className="mt-2 text-sm">Decisions are made about the newest investigation. <button type="button" onClick={() => loadRuns(sel)} className="font-semibold underline">Show the newest</button></p>}
            {old && decisionErr && <p role="alert" className="mt-2 text-sm font-semibold">{decisionErr}</p>}
            {!old && !hyp && <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">{result ? "No root cause was named, so there is no diagnosis to confirm. If you know the cause, you can enter it yourself." : "Available after an investigation."}</p>}
            {!old && observed.length > 0 && (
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
            {!old && (hyp || result) && (
              <div className="mt-3 space-y-4">
                <p className="text-sm">
                  Diagnosis: <b>{correction && (gate === "corrected" || gate === "approved" || gate === "blocked") ? `${correction.service}: ${correction.cause}` : hyp?.title ?? "none"}</b>
                  <span className="badge ml-2">{gate === "no-diagnosis" ? (hyp ? "NOT REVIEWED" : "NO DIAGNOSIS") : gate.toUpperCase()}</span>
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
                {incident?.scope && gate === "confirmed" && <p className="text-sm">The cause is confirmed. Actions, dry runs and the recovery check are under <a href="#remediation" className="font-semibold underline">Remediation</a>.</p>}
                {!incident?.scope && (gate === "confirmed" || gate === "corrected" || gate === "approved" || gate === "blocked") && (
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
                {!incident?.scope && can("remediation:approve") && gate === "approved" && (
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

          {incident?.scope && backend && (
            <section id="remediation" aria-label="Remediation" className="panel min-w-0 p-6 xl:col-span-3">
              <Remediation key={sel} api={api} incidentId={sel} orgId={org?.id} me={user?.email ?? null} role={org?.roleLabel} can={can} tick={`${runs?.[0]?.id ?? ""}-${gate}`} onChanged={() => refreshAudit(sel)} />
            </section>
          )}

          <section id="service-map" aria-label="Service map" className="panel min-w-0 p-6 xl:col-span-3">
            {analysis ? <>
              <ServiceMap key={result!.investigationId} map={mapOf(analysis)} items={[]} hasResult cite={(ids) => <Cite ids={ids} />} details={(name) => {
                const i = analysis.impact.find((x) => x.service === name), seen = analysis.observed.filter((o) => o.service === name);
                return <><p className="font-bold">{name}</p><p className="mt-1">{i ? <>{i.text} <Cite ids={i.evidence} /></> : "It sent no telemetry itself. Only its callers name it."}</p>
                  {i && i.path.length > 1 && <p className="mt-1">Way of the failure: {[...i.path].reverse().join(" → ")}</p>}
                  {seen.length > 0 && <ul className="mt-2 list-disc space-y-1 pl-5">{seen.map((o) => <li key={o.signal}>Observed: {o.text} <Cite ids={o.evidence} /></li>)}</ul>}</>;
              }} />
              <ImpactList a={analysis} />
            </> : <ServiceMap key={result ? `${sel}-${result.latencyMs}` : sel} map={result?.serviceMap} diagnosed={hyp?.service} items={result?.telemetry ?? []} hasResult={!!result} />}
          </section>

          {incident?.scope && (
            <section id="timeline" aria-label="Incident timeline" className="panel min-w-0 p-6 xl:col-span-3">
              {analysis && shot ? <IncidentTimeline key={saved!.run.id} a={analysis} start={shot.scope.windows.incident.start} /> : <><h2 className="panel-header font-display text-xl">Incident timeline</h2><p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">Available after an investigation.</p></>}
            </section>
          )}

          <section id="evidence" aria-label="Evidence" className={`min-w-0 xl:col-span-3 ${incident?.scope ? "panel p-6" : ""}`}>
            {incident?.scope ? <>
              <h2 className="panel-header font-display text-xl">Saved evidence</h2>
              {saved ? <SavedEvidence key={`${saved.run.id}-${hyp?.service}`} saved={saved} cited={analysis && hyp ? behind(analysis, hyp.service) : []} about={hyp?.service ?? null} /> : <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">Available after an investigation.</p>}
            </> : <EvidencePanel
              key={result ? `${sel}-${picked}` : sel}
              items={result?.telemetry ?? []}
              citations={hyp?.evidence ?? []}
              sourceLabel={incident?.source === "collected" ? "COLLECTED RUN" : incident?.source === "submitted" ? "USER-SUBMITTED" : "SYNTHETIC FIXTURE"}
            />}
          </section>

          {incident?.scope && (
            <section id="related" aria-label="Related incidents" className="panel min-w-0 p-6 xl:col-span-3">
              <RelatedIncidents key={sel} api={api} incident={incident} others={incidents.filter((i) => i.scope && i.id !== sel && i.scope.environment === incident.scope!.environment && i.scope.source === incident.scope!.source)} canDecide={can("diagnosis:review")} role={org?.roleLabel} tick={runs?.[0]?.id ?? ""} onDecided={() => refreshAudit(sel)} onOpen={(id) => { if (loading) return; select(id); document.getElementById("main")?.focus(); window.scrollTo({ top: 0 }); }} />
            </section>
          )}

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
              <ul className="font-mono-ui mt-3 space-y-1 text-xs [overflow-wrap:anywhere]">
                {[...entries].reverse().map((a) => <li key={a.id}><span className="opacity-60">{new Date(a.at).toLocaleString([], { hour12: false })}</span> [{a.action}] {a.detail} <span className="opacity-60">by {a.actor}</span></li>)}
              </ul>
            )}
          </section>
        </main>
        </EvidenceProvider>
      </div>
    </div>
  );
}
