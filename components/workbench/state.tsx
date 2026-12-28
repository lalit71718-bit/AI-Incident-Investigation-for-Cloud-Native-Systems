"use client";

import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { makeApi } from "@/lib/api";
import type { AuditEntry, GateState } from "@/lib/decisions";
import type { RecoveryReport } from "@/lib/recovery";
import type { Org } from "@/lib/session";
import { statusOf, type RunInfo, type SavedRun } from "@/lib/workbenchView";
import type { Incident } from "./incident";
import { EvidenceProvider } from "../SavedEvidence";
import type { ServiceMapData } from "../ServiceMap";
import type { Check, SopStep } from "../SopPanel";
import { hrefOf, type PageId } from "./pages";

export type Item = { id: string; kind: string; service: string; ts: string; text: string; value?: number };
export type Ev = { id: string; service?: string; verified: boolean; reason?: string; item?: Item };
export type Hyp = {
  title: string;
  service: string;
  confidence: "low" | "medium" | "high";
  rationale: string;
  evidence: Ev[];
  status: "confirmed-by-verifier" | "hypothesis" | "unsupported";
  check?: Check;
  figures?: string[]; // numbers in the text that the cited evidence does not contain
};
export type Result = {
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
export type Step = { name: string; detail: string };

/** How a result was made, in words. A configured key alone never counts as a model that ran. */
export const methodOf = (r: Result) => r.mode === "telemetry" ? "Found with fixed rules on stored telemetry. No AI model was used." : r.failed ? "The AI model gave no answer." : r.mode === "gemini" || r.mode === "gemini-adk" ? `Proposed by the AI model ${r.model ?? "Gemini"}.` : r.mode === "no-data" ? "Nothing was investigated: there is no telemetry." : "Found with offline rules. No AI model was used.";

/** A saved run in the form of every other result, so that the page needs no second way to show it. */
function resultOf(d: SavedRun): Result | null {
  const r = d.snapshot?.content?.result;
  return r ? { ...(r as unknown as Pick<Result, "hypotheses" | "steps" | "outcome" | "outcomeReason" | "analysis">), investigationId: d.run.id, mode: "telemetry", note: d.run.note ?? undefined, redactions: 0, tokensApprox: 0, latencyMs: d.run.latencyMs, telemetry: [] } : null;
}

/** A saved run of a reported incident (pasted lines, an alert or a live check). */
function reported(d: SavedRun): Result {
  return { investigationId: d.run.id, mode: d.run.mode as Result["mode"], model: d.run.model ?? undefined, note: d.run.note ?? undefined, failed: d.run.failed, outcome: (d.run.outcome ?? undefined) as Result["outcome"], redactions: 0, tokensApprox: 0, latencyMs: d.run.latencyMs, steps: d.run.steps ?? [], hypotheses: (d.run.hypotheses ?? []) as Hyp[], telemetry: (d.telemetry ?? []) as Item[] };
}

// The incident that was open last, only so that coming back from another page opens it again. The address always wins.
const key = (org?: string) => `aegis-incident-${org ?? "local"}`;
const recall = (org?: string) => { try { return window.sessionStorage.getItem(key(org)) ?? ""; } catch { return ""; } };
const remember = (org: string | undefined, id: string) => { try { window.sessionStorage.setItem(key(org), id); } catch { /* only a convenience */ } };

const linked = () => new URLSearchParams(window.location.search).get("incident") ?? "";
const NOT_HERE = "The incident of this link is not in this company. If you belong to another company, choose it at the top of the page.";

function useWorkbenchState(user: { email: string; name: string } | null, org: Org | null) {
  const api = useMemo(() => makeApi(org?.id), [org?.id]);
  const router = useRouter(), path = usePathname();
  // Only hides what the server would refuse anyway. Without login there are no roles.
  const can = (permission: string) => !org || org.permissions.includes(permission);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [listed, setListed] = useState(false);
  // The address says which incident is open, and nothing else does. Without one it is the last one, or the first of the list.
  const link = useSearchParams().get("incident") ?? "";
  const [last, setLast] = useState("");
  const [looked, setLooked] = useState(""); // the incident of a link that is not even in a new list
  const known = incidents.some((i) => i.id === link), sel = known ? link : last;
  const [geminiConfigured, setGemini] = useState(false);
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
  const [recovery, setRecovery] = useState<RecoveryReport | null>(null);
  const [recErr, setRecErr] = useState("");
  const [shown, setShown] = useState(sel);
  if (sel !== shown) { // another incident: nothing of the one before may stay on the page, not even for a moment
    setShown(sel); setLast(sel); setResult(null); setRuns(null); setSaved(null); setLiveSteps([]); setRecovery(null); setRecErr(""); setDecisionErr(""); setError(""); setGate("no-diagnosis"); setEntries([]); setPicked(0); setOpening(false);
  }

  const loadIncidentList = useCallback(async () => {
    try {
      const d = await api.get("/api/investigate");
      const has = (id: string) => d.incidents.some((i: Incident) => i.id === id);
      const asked = linked(), before = recall(org?.id);
      setIncidents(d.incidents);
      setGemini(d.geminiConfigured);
      setBackend(d.backend === "fastapi");
      setLast((cur) => cur || (has(before) ? before : d.incidents[0]?.id) || "");
      setLooked(has(asked) ? "" : asked);
    } catch (e) {
      setError(`Could not load incidents. ${(e as Error).message}`);
    } finally {
      setListed(true);
    }
  }, [api, org?.id]);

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

  useLayoutEffect(() => { wanted.current = sel; }, [sel]);
  useEffect(() => {
    refreshAudit(sel);
    if (sel && backend) loadRuns(sel);
  }, [sel, backend, refreshAudit, loadRuns]);

  const select = useCallback((id: string) => {
    if (linked() === id) return;
    const u = new URL(window.location.href);
    u.searchParams.set("incident", id);
    window.history.replaceState(null, "", u);
  }, []);
  useEffect(() => {
    if (!sel) return;
    remember(org?.id, sel);
    if (!link) select(sel); // so that the address can be copied, and a reload opens the same incident
  }, [sel, link, select, org?.id]);
  useEffect(() => {
    if (listed && link && !known && looked !== link) loadIncidentList(); // perhaps it is newer than the list
  }, [listed, link, known, looked, loadIncidentList]);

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

  const incident = incidents.find((i) => i.id === sel);
  /** Another page about the same incident. */
  const linkTo = (page: PageId) => `${hrefOf(page)}${sel ? `?incident=${encodeURIComponent(sel)}` : ""}`;

  async function run() {
    if (!sel) return;
    const id = sel, stored = !!incident?.scope;
    if (path !== hrefOf("investigation")) router.push(linkTo("investigation")); // its steps and its result appear there
    setLoading(true);
    setError("");
    setResult(null);
    setLiveSteps([]);
    setPicked(0);
    setRecovery(null);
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
    old ? "Earlier investigation" : review?.hypothesisIndex !== i ? "Not reviewed by a person" : review.action === "confirm" ? "Confirmed by a person" : review.action === "correct" ? "Corrected by a person" : "Rejected by a person";
  const finalService = gate === "no-diagnosis" || gate === "rejected" ? hyp?.service : (correction?.service ?? hyp?.service);

  async function checkRecovery(afterText: string) {
    setRecErr("");
    setRecovery(null);
    try {
      setRecovery((await api.send("POST", "/api/recovery", { incidentId: sel, service: finalService, afterText })).report);
    } catch (e) {
      setRecErr((e as Error).message);
    }
    await refreshAudit(sel);
  }

  return {
    api, user, org, can, linkTo, incidents, listed, geminiConfigured, backend, sel, select, incident, loading, opening, error: link && looked === link ? NOT_HERE : error, setError, liveSteps, run, takeIt, loadIncidentList, loadRuns, refreshAudit, runs, saved, setSaved,
    result, shot, analysis, observed, old, picked, setPicked, hyp, locked, gate, entries, sinceRun, review, reviewLabel, correction, finalService, post, decisionErr, recovery, recErr, checkRecovery,
    status: statusOf(gate, runs?.[0], entries.some((e) => e.action === "investigation_run")),
  };
}

export type WorkbenchState = ReturnType<typeof useWorkbenchState>;
const State = createContext<WorkbenchState | null>(null);

/** Everything the pages of the workbench share. It lives above the pages, so going from one to the next loads nothing again and a running investigation goes on. */
export function WorkbenchProvider({ user = null, org = null, children }: { user?: { email: string; name: string } | null; org?: Org | null; children: ReactNode }) {
  const state = useWorkbenchState(user, org);
  return <State value={state}><EvidenceProvider api={state.api} incidentId={state.sel} saved={state.saved}>{children}</EvidenceProvider></State>;
}

export function useWorkbench(): WorkbenchState {
  const state = useContext(State);
  if (!state) throw new Error("This part belongs inside the workbench.");
  return state;
}
