"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { makeApi } from "@/lib/api";
import { clock, figures, LOOK, options, RUN_WORD, STEPS, stepsDone, waitFor, type Check, type HistoryRun, type Recommendation, type RemediationView, type Request, type Run } from "@/lib/remediation";
import { utc, utcTime } from "@/lib/workbenchView";
import { Diff } from "./Diff";
import { Cite } from "./SavedEvidence";

const muted = "text-[rgba(5,5,5,0.68)]";
const small = "!px-4 !py-2 text-xs disabled:opacity-60";
const field = "mt-1 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#fffdf6] px-3 py-2 text-sm font-normal outline-none focus:ring-2 focus:ring-[#e048c4]";
type Act = (path: string, body: unknown, done: string) => Promise<boolean>;

const Badge = ({ state, label }: { state: string; label?: string }) => <span className={`badge !tracking-wide ${LOOK[state]?.[1] ?? ""}`}><span aria-hidden="true" className="mr-1">{LOOK[state]?.[0]}</span>{(label ?? state).toUpperCase()}</span>;
const List = ({ title, rows }: { title: string; rows: ReactNode[] }) => rows.length > 0 && <div className="min-w-0"><h4 className="text-xs font-bold tracking-widest">{title}</h4><ul className="mt-1 list-disc space-y-1 pl-5 text-sm">{rows.map((r, i) => <li key={i} className="break-words">{r}</li>)}</ul></div>;

/** Everything behind a recommendation, with links to the saved evidence of its own investigation. */
function Details({ r, run }: { r: Recommendation; run: { incidentId: string; runId: string } }) {
  const said = (rows: Recommendation["observed"]) => rows.map((o) => <span key={o.service + o.text}><b>{o.service}</b> {o.text} <Cite ids={o.evidence} run={run} /></span>);
  return (
    <div className="mt-3 grid gap-4 md:grid-cols-2">
      <List title="ROOT-CAUSE CANDIDATE" rows={[<span key="c">{r.cause.title}. Confidence {r.cause.confidence}: {r.cause.confidenceReasons.join("; ")} <Cite ids={r.evidence} run={run} /></span>]} />
      <List title="WHAT WAS OBSERVED AT THE TARGET" rows={said(r.observed)} />
      <List title="AFFECTED SERVICES" rows={r.affected.length ? said(r.affected) : ["No other service was seen to be affected."]} />
      <List title="EXPECTED EFFECT" rows={[r.expected, `How it is checked: ${r.action.verification}`]} />
      <List title={`RISK: ${r.risk.level.toUpperCase()}`} rows={r.risk.factors} />
      <List title="POSSIBLE SIDE EFFECTS" rows={[...r.sideEffects, `Way back: ${r.action.rollback}`]} />
      <List title="CONDITIONS" rows={[...r.action.preconditions, `Time limit: ${r.action.timeoutSeconds} seconds`]} />
      <List title="AGAINST IT, OR NOT KNOWN" rows={r.limits} />
    </div>
  );
}

/** The one change that would be taken back. A person approves exactly this commit. */
function Change({ r }: { r: NonNullable<Recommendation["release"]> }) {
  return (
    <details className="mt-2" data-testid="change"><summary className="cursor-pointer break-words text-xs font-semibold">The change that would be taken back: {r.title || "without a title"}{r.commit && <span className="font-mono-ui font-normal"> commit {r.commit.slice(0, 7)}</span>}</summary>
      <p className={`mt-2 text-xs ${muted}`}>Version {r.version || "not known"} live since {utc(r.at)}, first failure {utc(r.firstFailure)}{r.previousVersion && `, version before it ${r.previousVersion}`}. Files: {r.files || "not known"}.</p>
      {r.diff && <Diff text={r.diff} />}
    </details>
  );
}

function Suggestion({ r, view, incidentId, canAsk, busy, onAct }: { r: Recommendation; view: RemediationView; incidentId: string; canAsk: boolean; busy: boolean; onAct: Act }) {
  const open = view.requests.some((q) => ["pending", "approved", "executing"].includes(q.state) && !q.approvalExpired && q.investigationId === view.investigationId && q.target === r.target && q.recommendation.action.id === r.action.id);
  const mine = view.confirmedIndex === r.hypothesisIndex;
  return (
    <li className="min-w-0 rounded-2xl border border-[rgba(5,5,5,0.15)] p-4" data-testid={`recommendation-${r.action.id}`}>
      <p className="break-words text-sm font-bold">{r.action.name}: {r.target}</p>
      <div className="mt-2 flex flex-wrap gap-2"><span className="badge !tracking-wide">RISK {r.risk.level.toUpperCase()}</span><span className="badge !tracking-wide">EVIDENCE {r.strength.toUpperCase()}</span><span className={`badge !tracking-wide ${r.executable && view.executor.connected ? "badge-ink" : "!border !border-dashed !border-[#050505] !bg-transparent"}`}>{!r.executable ? "DRY RUN ONLY" : view.executor.connected ? "CAN BE EXECUTED IN THE TEST SHOP" : "DRY RUN ONLY: NO TEST SHOP"}</span></div>
      <p className="mt-2 text-sm">{r.why}</p>
      <p className={`mt-1 text-xs ${muted}`}>Evidence {r.strengthReason}.</p>
      {r.release && <Change r={r.release} />}
      {r.whyNotExecutable && <p className={`mt-1 text-xs ${muted}`}>{r.whyNotExecutable}</p>}
      <details className="mt-3"><summary className="cursor-pointer text-xs font-semibold">Evidence, risk and side effects</summary><Details r={r} run={{ incidentId, runId: view.investigationId! }} /></details>
      {canAsk && mine && !view.blockedBy && (open ? <p className="mt-3 text-xs font-semibold">Requested. See below.</p>
        : <button type="button" disabled={busy} onClick={() => onAct("", { recommendationSha256: r.sha256 }, "The approval was requested. Nothing was executed.")} aria-label={`Request approval: ${r.action.name} ${r.target}`} className={`btn-primary mt-3 ${small}`}>Request approval</button>)}
    </li>
  );
}

function DryRun({ run }: { run: Run }) {
  const r = run.result;
  return (
    <div className="mt-3 rounded-2xl border-2 border-dashed border-[rgba(5,5,5,0.35)] p-3" data-testid="dry-run">
      <p className="text-xs font-bold tracking-widest">DRY RUN: A SIMULATION, NOTHING WAS CHANGED</p>
      <p className="mt-1 text-sm"><b>{RUN_WORD[run.state]}.</b> {r.would}</p>
      <ul className="mt-2 space-y-1 text-sm">{r.conditions?.map((c) => <li key={c.id} className="flex gap-2"><span aria-hidden="true" className="font-bold">{c.ok ? "✓" : "✕"}</span><span className="min-w-0 break-words"><span className="sr-only">{c.ok ? "Met: " : "Not met: "}</span>{c.text}. <span className={muted}>{c.detail}</span></span></li>)}</ul>
      <details className="mt-2 text-sm"><summary className="cursor-pointer text-xs font-semibold">Expected result, risks and the check afterwards</summary><div className="mt-2 grid gap-3 md:grid-cols-2"><List title="EXPECTED RESULT" rows={[r.expected]} /><List title="RISKS" rows={r.risks ?? []} /><List title="CHECK AFTERWARDS" rows={[r.verification]} /><List title="WAY BACK" rows={[r.rollback]} /></div></details>
      <p className={`mt-2 text-xs ${muted}`}>{run.operator}, {utc(run.startedAt)}</p>
    </div>
  );
}

function Execution({ run }: { run: Run }) {
  const a = run.result.answer;
  return (
    <div className="mt-3 rounded-2xl border-2 border-[#050505] p-3" data-testid="execution">
      <p className="text-xs font-bold tracking-widest">EXECUTION IN THE TEST SHOP: REAL</p>
      <p className="mt-1 text-sm" role="status"><b>{RUN_WORD[run.state]}.</b> {run.error}{a?.takenBack ? ` Commit ${a.takenBack.slice(0, 7)} was taken back in Git with the new commit ${a.commit?.slice(0, 7)} (branch ${a.branch}). Its tests passed, it is on main, and version ${a.version} is live since ${utc(a.startedAfter ?? null)}.` : a?.startedAfter && ` The service was started again at ${utc(a.startedAfter)}.`} {run.state === "succeeded" && "This is not a recovery: only the telemetry can show that."}</p>
      <p className={`mt-2 text-xs ${muted}`}>{run.operator}, {utc(run.startedAt)}{run.endedAt && ` to ${utcTime(run.endedAt)}`}</p>
    </div>
  );
}

function Recovery({ check, older }: { check: Check; older: number }) {
  const c = check.content;
  if (!c || !check.verdict) return <p role="alert" className="mt-3 text-sm font-semibold">The checksum of this recovery check is wrong, so its result is not shown.</p>;
  const periods = [["usual", "In normal times"], ["before", `Before, ${utcTime(c.windows.before.start)} to ${utcTime(c.windows.before.end)}`], ["after", `After, ${utcTime(c.windows.after.start)} to ${utcTime(c.windows.after.end)}`]] as const;
  return (
    <div className="mt-3 rounded-2xl border border-[rgba(5,5,5,0.35)] p-3" data-testid="recovery">
      <div className="flex flex-wrap items-center gap-2"><p className="text-xs font-bold tracking-widest">RECOVERY, FROM TELEMETRY</p><Badge state={check.verdict} /></div>
      <p className="mt-2 text-sm">{c.reason}</p>
      {/* On a phone the cells stand below each other, so that before and after are both visible without scrolling sideways. */}
      <table aria-label="Before and after" className="mt-3 w-full text-left text-xs max-sm:block"><thead className="max-sm:sr-only"><tr className="border-b border-[rgba(5,5,5,0.15)]"><th scope="col" className="p-2">Service</th>{periods.map(([w, title]) => <th key={w} scope="col" className="p-2">{title}</th>)}</tr></thead>
        <tbody className="max-sm:block">{c.measured.map((m) => <tr key={m.service} className="border-b border-[rgba(5,5,5,0.09)] align-top max-sm:block max-sm:py-2"><th scope="row" className="p-2 max-sm:block max-sm:p-1">{m.service}</th>{periods.map(([w, title]) => <td key={w} className="p-2 max-sm:block max-sm:p-1"><span aria-hidden="true" className="font-semibold sm:hidden">{title}: </span>{figures(m[w])}</td>)}</tr>)}</tbody></table>
      <ul className="mt-3 space-y-1 text-sm">{c.signals.map((s) => <li key={s.service + s.signal} className="break-words"><b>{s.service}, {s.label}: {s.state}.</b> <span className={muted}>Before: {s.before}. After: {s.after}.</span></li>)}{c.newTrouble.map((n) => <li key={n.service + n.text}><b>New trouble:</b> {n.service}: {n.text}</li>)}</ul>
      <details className="mt-2 text-xs"><summary className="cursor-pointer font-semibold">Stored records behind this, and limits</summary><ul className="font-mono-ui mt-2 space-y-1 [overflow-wrap:anywhere]">{c.evidence.map((e) => <li key={e.window + e.record}>{e.window}, {utc(e.at)}, {e.service}: {e.text} (record {e.record})</li>)}</ul><ul className="mt-2 list-disc space-y-1 pl-5">{c.limits.map((l) => <li key={l}>{l}</li>)}</ul></details>
      <p className={`mt-2 text-xs ${muted}`}>{check.checkedBy}, {utc(check.at)}{older > 0 && `. ${older} earlier check(s) are kept.`}</p>
    </div>
  );
}

function Card({ q, base, orgId, can, me, busy, now, onAct }: { q: Request; base: string; orgId?: string; can: (p: string) => boolean; me: string | null; busy: boolean; now: number; onAct: Act }) {
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState<string | null>(null); // null: the confirmation is closed
  const o = options(q, can, me), done = stepsDone(q), wait = waitFor(q.execution?.watch?.checkFrom, now), dry = q.dryRuns.at(-1), back = q.recommendation.release;
  const decide = (decision: string, said: string) => onAct(`/${q.id}/decision`, { decision, reason, revision: q.revision }, said).then((ok) => { if (ok) setReason(""); });
  const link = (format: string) => `${base}/${q.id}/report?format=${format}${orgId ? `&org=${orgId}` : ""}`;
  return (
    <li className="min-w-0 rounded-2xl border border-[rgba(5,5,5,0.15)] p-4" data-testid="request">
      <div className="flex flex-wrap items-center gap-2"><Badge state={q.state} label={q.stateLabel} />{q.approvalExpired && <span className="badge !tracking-wide">APPROVAL ENDED</span>}{q.verifications.at(-1)?.verdict && <Badge state={q.verifications.at(-1)!.verdict!} />}</div>
      <p className="mt-2 break-words text-sm font-bold">{q.recommendation.action.name}: {q.target} <span className={`font-normal ${muted}`}>in {q.environment}, risk {q.risk}</span></p>
      <ol aria-label="Progress" className="mt-3 flex flex-wrap gap-1.5 text-xs">{STEPS.map((s, i) => <li key={s} className={`rounded-full border px-3 py-1 ${done[i] ? "border-[#050505] bg-[#050505] text-[#ece8dc]" : "border-[rgba(5,5,5,0.25)]"}`}><span aria-hidden="true">{done[i] ? "✓ " : `${i + 1}. `}</span>{s}<span className="sr-only">{done[i] ? ": done" : ": not done"}</span></li>)}</ol>
      <ul className="mt-3 space-y-1 text-sm">
        <li>Requested by {q.requestedBy}, {utc(q.requestedAt)}</li>
        {q.decidedAt && <li><b>{q.state === "rejected" ? "Rejected" : "Approved"}</b> by {q.decidedBy}, {utc(q.decidedAt)}: {q.decisionReason}{q.selfApproved && <span className="font-semibold"> (the same person who requested it)</span>}{q.state === "approved" && !q.approvalExpired && <span className={muted}> Valid until {utcTime(q.approvalExpiresAt!)} UTC.</span>}</li>}
        {q.cancelReason && <li><b>Cancelled</b> by {q.cancelledBy}: {q.cancelReason}</li>}
      </ul>
      <details className="mt-3"><summary className="cursor-pointer text-xs font-semibold">Why this was recommended</summary><p className="mt-2 text-sm">{q.recommendation.why}</p>{back && <Change r={back} />}<Details r={q.recommendation} run={{ incidentId: decodeURIComponent(base.split("/")[3]), runId: q.investigationId }} /></details>
      {dry && !q.execution && <DryRun run={dry} />}
      {q.execution && <Execution run={q.execution} />}
      {q.verifications.length > 0 && <Recovery check={q.verifications.at(-1)!} older={q.verifications.length - 1} />}
      {o.hint && <p className="mt-3 text-sm">{o.hint}</p>}
      {(o.decide || o.cancel) && (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="min-w-[14rem] flex-1 text-xs font-semibold">Reason (needed)<input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} className={field} /></label>
          {o.decide && <><button type="button" disabled={busy || reason.trim().length < 3} onClick={() => decide("approve", "Approved. Nothing was executed yet.")} className={`btn-primary ${small}`}>Approve</button><button type="button" disabled={busy || reason.trim().length < 3} onClick={() => decide("reject", "Rejected. Nothing was executed.")} className={`btn-ink ${small}`}>Reject</button></>}
          {o.cancel && <button type="button" disabled={busy || reason.trim().length < 3} onClick={() => decide("cancel", "Cancelled. Nothing was executed.")} className={`btn-secondary ${small}`}>Cancel request</button>}
        </div>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {o.dryRun && <button type="button" disabled={busy} onClick={() => onAct(`/${q.id}/dry-run`, {}, "The dry run is done. Nothing was changed.")} className={`btn-secondary ${small}`}>{dry ? "Dry run again" : "Dry run"}</button>}
        {o.execute && typed === null && <button type="button" disabled={busy} onClick={() => setTyped("")} className={`btn-ink ${small}`}>Execute…</button>}
        {o.check && <button type="button" disabled={busy || wait > 0} onClick={() => onAct(`/${q.id}/recovery`, {}, "The recovery was checked with telemetry.")} className={`btn-primary ${small}`}>{wait > 0 ? `Recovery check possible in ${clock(wait)}` : q.verifications.length ? "Check recovery again" : "Check recovery"}</button>}
        {(["md", "json"] as const).map((f) => <a key={f} href={link(f)} className={`btn-secondary ${small}`} {...(f === "json" ? { target: "_blank", rel: "noopener" } : {})}>Report ({f === "md" ? "Markdown" : "JSON"})</a>)}
      </div>
      {o.execute && typed !== null && (
        <form className="mt-3 rounded-2xl border-2 border-[#050505] bg-[rgba(224,72,196,0.14)] p-3" onSubmit={(e) => { e.preventDefault(); onAct(`/${q.id}/execute`, { revision: q.revision, confirm: typed }, "The execution has ended. Its result is below. Whether the service recovered is checked with telemetry next.").then(() => setTyped(null)); }}>
          <p className="text-sm font-bold">This is real: {back ? `the change "${back.title || back.commit?.slice(0, 7)}" of ${q.target} will be taken back in Git, tested, built and deployed` : `${q.target} in the test shop will be restarted`}.</p>
          <p className="mt-1 text-sm">{q.recommendation.sideEffects[0]}. {back ? `This can take up to ${q.recommendation.action.timeoutSeconds} seconds.` : "It cannot be undone."}</p>
          <label className="mt-2 block text-xs font-semibold">Type <b>{q.target}</b> to confirm<input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} className={field} /></label>
          <div className="mt-3 flex flex-wrap gap-2"><button type="submit" disabled={busy || typed !== q.target} className={`btn-ink ${small}`}>{busy ? "Working…" : "Execute now"}</button><button type="button" disabled={busy} onClick={() => setTyped(null)} className={`btn-secondary ${small}`}>Do not execute</button></div>
        </form>
      )}
    </li>
  );
}

function History({ api, tick }: { api: ReturnType<typeof makeApi>; tick: string }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<HistoryRun[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!open) return;
    let current = true;
    api.get("/api/orgs/remediation-history").then((d) => { if (current) { setRows(d.runs); setError(""); } }, (e) => { if (current) setError((e as Error).message); });
    return () => { current = false; };
  }, [api, open, tick]);
  return (
    <details className="mt-5 border-t border-[rgba(5,5,5,0.09)] pt-4" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer text-sm font-bold">History of all incidents of your company</summary>
      {error ? <p role="alert" className="mt-2 text-sm font-semibold">{error}</p> : !rows ? <p role="status" className="mt-2 text-sm">Loading…</p> : !rows.length ? <p className={`mt-2 text-sm ${muted}`}>There was no dry run and no execution yet.</p> : (
        <div className="mt-2 overflow-x-auto" tabIndex={0} role="region" aria-label="Execution history">
          <table className="w-full min-w-[46rem] text-left text-xs"><thead><tr className="border-b border-[rgba(5,5,5,0.15)]">{["Time", "Kind", "Action", "Incident", "Result", "Operator", "Approved by", "Recovery"].map((h) => <th key={h} scope="col" className="p-2">{h}</th>)}</tr></thead>
            <tbody>{rows.map((r) => <tr key={r.id} className="border-b border-[rgba(5,5,5,0.09)] align-top"><td className="p-2">{utc(r.startedAt)}</td><td className="p-2 font-semibold">{r.simulation ? "Dry run" : "REAL"}</td><td className="p-2">{r.action}, {r.target}</td><td className="p-2">{r.incidentTitle}</td><td className="p-2">{RUN_WORD[r.state]}{r.error && `: ${r.error}`}</td><td className="p-2">{r.operator}</td><td className="p-2">{r.approvedBy ?? "–"}</td><td className="p-2">{r.simulation ? "–" : r.verification ? <Badge state={r.verification} /> : "not checked"}</td></tr>)}</tbody></table>
        </div>
      )}
    </details>
  );
}

/** From the recommendation to the checked recovery. The server decides about every step again; this only shows it and hides what it would refuse. */
export function Remediation({ api, incidentId, orgId, me, role, can, tick, onChanged }: { api: ReturnType<typeof makeApi>; incidentId: string; orgId?: string; me: string | null; role?: string; can: (p: string) => boolean; tick: string; onChanged: () => void }) {
  const base = `/api/incidents/${encodeURIComponent(incidentId)}/remediation`;
  const [view, setView] = useState<RemediationView | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const load = useCallback(() => api.get(base).then((d) => setView(d)), [api, base]);
  useEffect(() => {
    let current = true;
    api.get(base).then((d) => { if (current) { setView(d); setError(""); } }, (e) => { if (current) setError((e as Error).message); });
    return () => { current = false; };
  }, [api, base, tick]);

  // Several people work on one request, so the page looks again by itself: often while something runs, now and then while a decision is open.
  const every = view?.requests.some((q) => q.state === "executing") ? 4000 : view?.requests.some((q) => q.state === "pending" || q.state === "approved") ? 10000 : 0;
  const waiting = !!view?.requests.some((q) => waitFor(q.execution?.watch?.checkFrom, now) > 0);
  useEffect(() => {
    if (!every || busy) return;
    const t = setInterval(() => load().catch(() => {}), every);
    return () => clearInterval(t);
  }, [every, busy, load]);
  useEffect(() => {
    if (!waiting) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [waiting]);

  const act: Act = async (path, body, said) => {
    setBusy(true);
    setError("");
    setDone("");
    let ok = true;
    try {
      await api.send("POST", base + path, body);
      setDone(said);
    } catch (e) {
      ok = false;
      setError((e as Error).message);
    }
    await load().catch(() => {});
    setNow(Date.now());
    onChanged();
    setBusy(false);
    return ok;
  };

  const [closed, open] = [view?.requests.filter((q) => q.state === "rejected" || q.state === "cancelled") ?? [], view?.requests.filter((q) => q.state !== "rejected" && q.state !== "cancelled") ?? []];
  const card = (q: Request) => <Card key={q.id} q={q} base={base} orgId={orgId} can={can} me={me} busy={busy} now={now} onAct={act} />;
  return (
    <>
      <h2 className="panel-header font-display text-xl">Remediation</h2>
      <p className={`mt-1 max-w-3xl text-xs ${muted}`}>AEGIS recommends with fixed rules, a person decides, and only the telemetry can show a recovery. Nothing is executed without an approval, and only ever in the isolated test shop.</p>
      {!can("investigate") && <p className="mt-3 text-sm">Your role{role ? ` (${role})` : ""} can read this, but not request, approve or execute.</p>}
      {busy && <p role="status" className="mt-3 text-sm font-semibold">Working…</p>}
      {error && <p role="alert" className="mt-3 rounded-xl border-2 border-[#a3261c] px-3 py-2 text-sm font-semibold">{error}</p>}
      {done && <p role="status" className="mt-3 text-sm font-semibold">{done}</p>}
      {!view && !error && <p role="status" className="mt-3 text-sm">Loading…</p>}
      {view && <>
        <p className="mt-3 text-sm"><b>{view.executor.connected ? "The test shop is connected." : "Dry runs only."}</b> {view.executor.reason}</p>
        <section aria-label="Recommendations" className="mt-4">
          <h3 className="text-sm font-bold">Recommendations ({view.recommendations.length})</h3>
          {view.blockedBy && <p role="note" className="mt-2 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm">{view.blockedBy}</p>}
          {view.insufficient && <div className="mt-2 text-sm"><p>{view.insufficient.text}</p>{view.insufficient.missing.length > 0 && <ul className="mt-1 list-disc pl-5">{view.insufficient.missing.map((m) => <li key={m.text}>{m.text} <span className={muted}>{m.wouldHelp}</span></li>)}</ul>}</div>}
          <ul className="mt-2 grid gap-3 lg:grid-cols-2">{view.recommendations.map((r) => <Suggestion key={r.sha256} r={r} view={view} incidentId={incidentId} canAsk={can("investigate")} busy={busy} onAct={act} />)}</ul>
        </section>
        <section aria-label="Requested actions" className="mt-5">
          <h3 className="text-sm font-bold">Requested actions ({view.requests.length})</h3>
          {!view.requests.length && <p className={`mt-1 text-sm ${muted}`}>No action was requested for this incident.</p>}
          <ul className="mt-2 grid gap-3">{open.map(card)}</ul>
          {closed.length > 0 && <details className="mt-3"><summary className="cursor-pointer text-xs font-semibold">Rejected and cancelled ({closed.length})</summary><ul className="mt-2 grid gap-3">{closed.map(card)}</ul></details>}
        </section>
        <History api={api} tick={`${view.requests.map((q) => q.revision).join()}-${view.requests.flatMap((q) => [...q.dryRuns, ...q.verifications]).length}`} />
      </>}
    </>
  );
}
