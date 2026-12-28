"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import type { makeApi } from "@/lib/api";
import { clock, figures, options, RUN_WORD, STEPS, stepsDone, waitFor, type Check, type Figures, type HistoryRun, type Recommendation, type RemediationView, type Request, type Run } from "@/lib/remediation";
import { utc, utcTime } from "@/lib/workbenchView";
import { Diff } from "./Diff";
import { Cite } from "./SavedEvidence";
import { capital, Card, Empty, Fact, Pill, Table, type Tone } from "./workbench/ui";

const muted = "text-ui-ink2";
const field = "mt-1.5 w-full min-h-11 rounded-lg border border-ui-line2 bg-ui-field px-3 py-2 text-[15px] font-normal outline-none focus:ring-2 focus:ring-ui-focus";
type Act = (path: string, body: unknown, done: string) => Promise<boolean>;

// "completed" is no success sign: only the telemetry can show that the service recovered.
const LOOK: Record<string, [tone: Tone, sign: string]> = {
  pending: ["warn", "◌"], approved: ["good", "✓"], rejected: ["bad", "✕"], executing: ["warn", "▶"], completed: ["quiet", "■"], failed: ["bad", "!"], cancelled: ["quiet", "–"],
  recovered: ["good", "✓"], "partially recovered": ["warn", "◐"], "not recovered": ["bad", "✕"], "insufficient evidence": ["quiet", "?"],
};
const State = ({ state, label }: { state: string; label?: string }) => <Pill tone={LOOK[state]?.[0]} sign={LOOK[state]?.[1]} className="state">{label ?? capital(state)}</Pill>;
const List = ({ title, rows }: { title: string; rows: ReactNode[] }) => rows.length > 0 && <div className="min-w-0"><h4 className="text-[15px] font-semibold">{title}</h4><ul className="mt-1.5 list-disc space-y-1.5 pl-5 text-[15px] leading-relaxed">{rows.map((r, i) => <li key={i} className="break-words">{r}</li>)}</ul></div>;
const More = ({ title, children, open }: { title: ReactNode; children: ReactNode; open?: boolean }) => <details open={open} className="text-[15px]"><summary className="w-fit cursor-pointer break-words font-semibold">{title}</summary><div className="mt-3">{children}</div></details>;

/** Everything behind a recommendation, with links to the saved evidence of its own investigation. */
function Details({ r, run }: { r: Recommendation; run: { incidentId: string; runId: string } }) {
  const said = (rows: Recommendation["observed"]) => rows.map((o) => <span key={o.service + o.text}><b>{o.service}</b> {o.text} <Cite ids={o.evidence} run={run} /></span>);
  return (
    <div className="grid gap-x-10 gap-y-5 md:grid-cols-2">
      <List title="Root-cause candidate" rows={[<span key="c">{r.cause.title}. Confidence {r.cause.confidence}: {r.cause.confidenceReasons.join("; ")} <Cite ids={r.evidence} run={run} /></span>]} />
      <List title="What was observed at the target" rows={said(r.observed)} />
      <List title="Affected services" rows={r.affected.length ? said(r.affected) : ["No other service was seen to be affected."]} />
      <List title="Expected effect" rows={[r.expected, `How it is checked: ${r.action.verification}`]} />
      <List title={`Risk: ${r.risk.level}`} rows={r.risk.factors} />
      <List title="Possible side effects" rows={[...r.sideEffects, `Way back: ${r.action.rollback}`]} />
      <List title="Conditions" rows={[...r.action.preconditions, `Time limit: ${r.action.timeoutSeconds} seconds`]} />
      <List title="Against it, or not known" rows={r.limits} />
    </div>
  );
}

/** The one change that would be taken back. A person approves exactly this commit. */
function Change({ r }: { r: NonNullable<Recommendation["release"]> }) {
  return (
    <div data-testid="change"><More title={<>The change that would be taken back: {r.title || "without a title"}{r.commit && <span className="font-mono-ui text-sm font-normal"> ({r.commit.slice(0, 7)})</span>}</>}>
      <p className={`leading-relaxed ${muted}`}>Version {r.version || "not known"} live since {utc(r.at)}, first failure {utc(r.firstFailure)}{r.previousVersion && `, version before it ${r.previousVersion}`}. Files: {r.files || "not known"}.</p>
      {r.diff && <Diff text={r.diff} />}
    </More></div>
  );
}

function Suggestion({ r, view, incidentId, canAsk, busy, onAct }: { r: Recommendation; view: RemediationView; incidentId: string; canAsk: boolean; busy: boolean; onAct: Act }) {
  const open = view.requests.some((q) => ["pending", "approved", "executing"].includes(q.state) && !q.approvalExpired && q.investigationId === view.investigationId && q.target === r.target && q.recommendation.action.id === r.action.id);
  const mine = view.confirmedIndex === r.hypothesisIndex;
  return (
    <li className="flex min-w-0 flex-col gap-4 rounded-xl border border-ui-line p-5" data-testid={`recommendation-${r.action.id}`}>
      <div>
        <h3 className="break-words text-[17px] font-semibold leading-snug">{r.action.name}: {r.target}</h3>
        <p className="mt-2 text-[15px] leading-relaxed">{r.why}</p>
      </div>
      <dl className="grid grid-cols-2 gap-x-5 gap-y-3 border-y border-ui-line py-4 sm:grid-cols-3">
        <Fact name="Risk">{capital(r.risk.level)}</Fact>
        <Fact name="Evidence">{capital(r.strength)}</Fact>
        <Fact name="Can AEGIS do it?">{!r.executable ? "Dry run only" : view.executor.connected ? "Yes, in the test shop" : "Dry run only: no test shop"}</Fact>
      </dl>
      {r.whyNotExecutable && <p className={`text-sm leading-relaxed ${muted}`}>{r.whyNotExecutable}</p>}
      {r.release && <Change r={r.release} />}
      <More title="Evidence, risk and side effects"><p className={`mb-4 leading-relaxed ${muted}`}>Evidence {r.strengthReason}.</p><Details r={r} run={{ incidentId, runId: view.investigationId! }} /></More>
      {canAsk && mine && !view.blockedBy && <div className="mt-auto">{open ? <p className="text-[15px] font-semibold">Requested. See above.</p>
        : <button type="button" disabled={busy} onClick={() => onAct("", { recommendationSha256: r.sha256 }, "The approval was requested. Nothing was executed.")} aria-label={`Request approval: ${r.action.name} ${r.target}`} className="btn-primary text-sm">Request approval</button>}</div>}
    </li>
  );
}

const box = "rounded-xl border border-ui-line p-5";

function DryRun({ run }: { run: Run }) {
  const r = run.result;
  return (
    <section className={`${box} border-dashed !border-ui-line2`} data-testid="dry-run">
      <h4 className="text-[17px] font-semibold">Dry run: a simulation, nothing was changed</h4>
      <p className="mt-1.5 text-[15px] leading-relaxed"><b>{RUN_WORD[run.state]}.</b> {r.would}</p>
      <ul className="mt-4 space-y-2 text-[15px] leading-relaxed">{r.conditions?.map((c) => <li key={c.id} className="flex gap-3"><span aria-hidden="true" className={`font-bold ${c.ok ? "text-ui-good" : "text-ui-bad"}`}>{c.ok ? "✓" : "✕"}</span><span className="min-w-0 break-words"><span className="sr-only">{c.ok ? "Met: " : "Not met: "}</span>{c.text}. <span className={muted}>{c.detail}</span></span></li>)}</ul>
      <div className="mt-4"><More title="Expected result, risks and the check afterwards"><div className="grid gap-x-10 gap-y-5 md:grid-cols-2"><List title="Expected result" rows={[r.expected]} /><List title="Risks" rows={r.risks ?? []} /><List title="Check afterwards" rows={[r.verification]} /><List title="Way back" rows={[r.rollback]} /></div></More></div>
      <p className={`mt-4 text-sm ${muted}`}>{run.operator}, {utc(run.startedAt)}</p>
    </section>
  );
}

function Execution({ run }: { run: Run }) {
  const a = run.result.answer;
  return (
    <section className={box} data-testid="execution">
      <h4 className="text-[17px] font-semibold">What was really done in the test shop</h4>
      <p className="mt-1.5 text-[15px] leading-relaxed" role="status"><b>{RUN_WORD[run.state]}.</b> {run.error}{a?.takenBack ? ` Commit ${a.takenBack.slice(0, 7)} was taken back in Git with the new commit ${a.commit?.slice(0, 7)} (branch ${a.branch}). Its tests passed, it is on main, and version ${a.version} is live since ${utc(a.startedAfter ?? null)}.` : a?.startedAfter && ` The service was started again at ${utc(a.startedAfter)}.`} {run.state === "succeeded" && "This is not a recovery: only the telemetry can show that."}</p>
      <p className={`mt-3 text-sm ${muted}`}>{run.operator}, {utc(run.startedAt)}{run.endedAt && ` to ${utcTime(run.endedAt)}`}</p>
    </section>
  );
}

const share = (f: Figures) => (f.failedShare === null ? "No data" : `${(f.failedShare * 100).toFixed(f.failedShare > 0 && f.failedShare < 0.1 ? 1 : 0)}%`);

function Recovery({ check, older }: { check: Check; older: number }) {
  const c = check.content;
  if (!c || !check.verdict) return <p role="alert" className="text-[15px] font-semibold">The checksum of this recovery check is wrong, so its result is not shown.</p>;
  const periods = [["usual", "In normal times", ""], ["before", "Before the repair", `${utcTime(c.windows.before.start)} to ${utcTime(c.windows.before.end)}`], ["after", "After the repair", `${utcTime(c.windows.after.start)} to ${utcTime(c.windows.after.end)}`]] as const;
  return (
    <section className={box} data-testid="recovery">
      <div className="flex flex-wrap items-center gap-3"><h4 className="text-[17px] font-semibold">Did it help? The telemetry says</h4><State state={check.verdict} /></div>
      <p className="mt-1.5 max-w-[80ch] text-[15px] leading-relaxed">{c.reason}</p>
      {/* On a phone the cells stand below each other, so that before and after are both visible without scrolling sideways. */}
      <table aria-label="Before and after" className="mt-5 w-full text-left text-[15px] max-sm:block"><caption className={`pb-2 text-left text-sm max-sm:block ${muted}`}>Failed requests</caption><thead className="text-[13px] text-ui-ink2 max-sm:sr-only"><tr className="border-b border-ui-line"><th scope="col" className="py-2 pr-4 font-medium">Service</th>{periods.map(([w, title, time]) => <th key={w} scope="col" className="py-2 pr-4 font-medium">{title}{time && <span className="figure block font-normal">{time}</span>}</th>)}</tr></thead>
        <tbody className="max-sm:block">{c.measured.map((m) => <tr key={m.service} className="border-b border-ui-line align-top max-sm:block max-sm:py-3"><th scope="row" className="whitespace-nowrap py-3 pr-4 font-semibold max-sm:block max-sm:py-1">{m.service}</th>{periods.map(([w, title]) => <td key={w} className="py-3 pr-4 max-sm:block max-sm:py-1"><span aria-hidden="true" className="font-medium sm:hidden">{title}: </span><span className={`font-display figure text-[1.375rem] leading-none ${w !== "usual" && m[w].failedShare !== null ? m[w].failedShare! > 0.02 ? "text-ui-bad" : "text-ui-good" : ""}`}>{share(m[w])}</span><span className={`mt-1 block text-[13px] ${muted}`}>{figures(m[w])}</span></td>)}</tr>)}</tbody></table>
      {c.signals.length > 0 && <div className="mt-5"><More title={`Every sign on its own (${c.signals.length})`} open={check.verdict !== "recovered"}><ul className="space-y-2 leading-relaxed">{c.signals.map((s) => <li key={s.service + s.signal} className="break-words"><b>{s.service}, {s.label}: {s.state}.</b> <span className={muted}>Before: {s.before}. After: {s.after}.</span></li>)}</ul></More></div>}
      <ul className="mt-3 space-y-2 text-[15px] leading-relaxed empty:hidden">{c.newTrouble.map((n) => <li key={n.service + n.text}><b>New trouble:</b> {n.service}: {n.text}</li>)}</ul>
      <div className="mt-4"><More title="Stored records behind this, and limits"><ul className="font-mono-ui space-y-1.5 text-[13px] [overflow-wrap:anywhere]">{c.evidence.map((e) => <li key={e.window + e.record}>{e.window}, {utc(e.at)}, {e.service}: {e.text} (record {e.record})</li>)}</ul><ul className="mt-3 list-disc space-y-1.5 pl-5">{c.limits.map((l) => <li key={l}>{l}</li>)}</ul></More></div>
      <p className={`mt-4 text-sm ${muted}`}>{check.checkedBy}, {utc(check.at)}{older > 0 && `. ${older} earlier check(s) are kept.`}</p>
    </section>
  );
}

/** The five steps from the recommendation to the checked recovery, with the person and the time of each. */
function Progress({ q }: { q: Request }) {
  const done = stepsDone(q), dry = q.dryRuns.at(-1), check = q.verifications.at(-1);
  const who = [q.requestedBy, q.decidedAt ? q.decidedBy : null, dry?.operator, q.execution?.operator, check?.checkedBy], when = [q.requestedAt, q.decidedAt, dry?.startedAt, q.execution?.startedAt, check?.at];
  return (
    <ol aria-label="Progress" className="grid gap-y-4 md:grid-cols-5">
      {STEPS.map((s, i) => (
        <li key={s} className="relative flex min-w-0 gap-3 md:block md:pr-4">
          {i < STEPS.length - 1 && <span aria-hidden="true" className={`absolute left-[13px] top-7 h-full w-0.5 md:left-7 md:top-[13px] md:h-0.5 md:w-[calc(100%-1.75rem)] ${done[i + 1] ? "bg-ui-ink" : "bg-ui-line"}`} />}
          <span aria-hidden="true" className={`figure relative grid h-7 w-7 shrink-0 place-items-center rounded-full text-sm font-semibold ${done[i] ? "bg-ui-inv text-ui-oninv" : "border border-ui-line2 bg-ui-panel text-ui-ink2"}`}>{done[i] ? "✓" : i + 1}</span>
          <span className="min-w-0 md:mt-2 md:block"><span className={`block text-[15px] font-semibold ${done[i] ? "" : muted}`}>{s}<span className="sr-only">{done[i] ? ": done" : ": not done"}</span></span>
            {done[i] && who[i] && <span className={`block truncate text-[13px] ${muted}`} title={who[i]!}>{who[i]}<br /><span className="figure">{when[i] && `${utcTime(when[i]!)} UTC`}</span></span>}</span>
        </li>
      ))}
    </ol>
  );
}

function RequestCard({ q, base, orgId, can, me, busy, now, onAct }: { q: Request; base: string; orgId?: string; can: (p: string) => boolean; me: string | null; busy: boolean; now: number; onAct: Act }) {
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState<string | null>(null); // null: the confirmation is closed
  const o = options(q, can, me), wait = waitFor(q.execution?.watch?.checkFrom, now), dry = q.dryRuns.at(-1), back = q.recommendation.release;
  const decide = (decision: string, said: string) => onAct(`/${q.id}/decision`, { decision, reason, revision: q.revision }, said).then((ok) => { if (ok) setReason(""); });
  const link = (format: string) => `${base}/${q.id}/report?format=${format}${orgId ? `&org=${orgId}` : ""}`;
  return (
    <li className="panel grid min-w-0 gap-5 p-5 md:p-6 [&>*]:min-w-0" data-testid="request">
      <div>
        <div className="flex flex-wrap items-center gap-2"><State state={q.state} label={q.stateLabel} />{q.approvalExpired && <Pill>Approval ended</Pill>}{q.verifications.at(-1)?.verdict && <State state={q.verifications.at(-1)!.verdict!} />}</div>
        <h3 className="font-display mt-2.5 break-words text-[1.375rem] leading-tight">{q.recommendation.action.name}: {q.target}</h3>
        <p className={`mt-1 text-[15px] ${muted}`}>Environment {q.environment}, risk {q.risk}</p>
      </div>
      <Progress q={q} />
      <ul className="space-y-1.5 border-t border-ui-line pt-4 text-[15px] leading-relaxed">
        <li>Requested by {q.requestedBy}, {utc(q.requestedAt)}</li>
        {q.decidedAt && <li><b>{q.state === "rejected" ? "Rejected" : "Approved"}</b> by {q.decidedBy}, {utc(q.decidedAt)}: {q.decisionReason}{q.selfApproved && <span className="font-semibold"> (the same person who requested it)</span>}{q.state === "approved" && !q.approvalExpired && <span className={muted}> Valid until {utcTime(q.approvalExpiresAt!)} UTC.</span>}</li>}
        {q.cancelReason && <li><b>Cancelled</b> by {q.cancelledBy}: {q.cancelReason}</li>}
      </ul>
      {q.verifications.length > 0 && <Recovery check={q.verifications.at(-1)!} older={q.verifications.length - 1} />}
      {q.execution && <Execution run={q.execution} />}
      {dry && !q.execution && <DryRun run={dry} />}
      <More title="Why this was recommended"><p className="max-w-[80ch] leading-relaxed">{q.recommendation.why}</p>{back && <div className="mt-4"><Change r={back} /></div>}<div className="mt-5"><Details r={q.recommendation} run={{ incidentId: decodeURIComponent(base.split("/")[3]), runId: q.investigationId }} /></div></More>
      {o.hint && <p className="rounded-lg bg-ui-well px-4 py-3 text-[15px] leading-relaxed">{o.hint}</p>}
      {(o.decide || o.cancel) && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="min-w-[14rem] flex-1 text-sm font-semibold">Reason (needed)<input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} className={field} /></label>
          {o.decide && <><button type="button" disabled={busy || reason.trim().length < 3} onClick={() => decide("approve", "Approved. Nothing was executed yet.")} className="btn-primary !min-h-11 text-sm">Approve</button><button type="button" disabled={busy || reason.trim().length < 3} onClick={() => decide("reject", "Rejected. Nothing was executed.")} className="btn-secondary !min-h-11 text-sm">Reject</button></>}
          {o.cancel && <button type="button" disabled={busy || reason.trim().length < 3} onClick={() => decide("cancel", "Cancelled. Nothing was executed.")} className="btn-secondary !min-h-11 text-sm">Cancel request</button>}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {o.execute && typed === null && <button type="button" disabled={busy} onClick={() => setTyped("")} className="btn-primary text-sm">Execute…</button>}
        {o.dryRun && <button type="button" disabled={busy} onClick={() => onAct(`/${q.id}/dry-run`, {}, "The dry run is done. Nothing was changed.")} className={`${dry ? "btn-secondary" : "btn-primary"} text-sm`}>{dry ? "Dry run again" : "Dry run"}</button>}
        {o.check && <button type="button" disabled={busy || wait > 0} onClick={() => onAct(`/${q.id}/recovery`, {}, "The recovery was checked with telemetry.")} className={`${q.verifications.length ? "btn-secondary" : "btn-primary"} text-sm`}>{wait > 0 ? `Recovery check possible in ${clock(wait)}` : q.verifications.length ? "Check recovery again" : "Check recovery"}</button>}
        {(["md", "json"] as const).map((f) => <a key={f} href={link(f)} className="btn-secondary text-sm" {...(f === "json" ? { target: "_blank", rel: "noopener" } : {})}>Report ({f === "md" ? "Markdown" : "JSON"})</a>)}
      </div>
      {o.execute && typed !== null && (
        <form className="rounded-xl border-2 border-ui-ink p-5" onSubmit={(e) => { e.preventDefault(); onAct(`/${q.id}/execute`, { revision: q.revision, confirm: typed }, "The execution has ended. Its result is below. Whether the service recovered is checked with telemetry next.").then(() => setTyped(null)); }}>
          <p className="text-[17px] font-semibold leading-snug">This is real: {back ? `the change "${back.title || back.commit?.slice(0, 7)}" of ${q.target} will be taken back in Git, tested, built and deployed` : `${q.target} in the test shop will be restarted`}.</p>
          <p className="mt-1.5 text-[15px] leading-relaxed">{q.recommendation.sideEffects[0]}. {back ? `This can take up to ${q.recommendation.action.timeoutSeconds} seconds.` : "It cannot be undone."}</p>
          <label className="mt-4 block text-sm font-semibold">Type <b>{q.target}</b> to confirm<input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} className={field} /></label>
          <div className="mt-4 flex flex-wrap gap-2"><button type="submit" disabled={busy || typed !== q.target} className="btn-primary text-sm">{busy ? "Working…" : "Execute now"}</button><button type="button" disabled={busy} onClick={() => setTyped(null)} className="btn-secondary text-sm">Do not execute</button></div>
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
    <details className="panel overflow-hidden" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer px-5 py-4 text-[17px] font-semibold hover:bg-ui-hover md:px-6">History of all incidents of your company</summary>
      {error ? <p role="alert" className="px-5 pb-5 text-[15px] font-semibold md:px-6">{error}</p> : !rows ? <p role="status" className="px-5 pb-5 text-[15px] md:px-6">Loading…</p> : !rows.length ? <p className={`px-5 pb-5 text-[15px] md:px-6 ${muted}`}>There was no dry run and no execution yet.</p> : (
        <div className="border-t border-ui-line"><Table label="Execution history" head={["Time (UTC)", "Kind", "Action", "Incident", "Result", "Who", "Recovery"]} min="58rem">
          {rows.map((r) => <tr key={r.id}><td className="figure whitespace-nowrap text-ui-ink2">{utc(r.startedAt).replace(" UTC", "")}</td><td className="font-semibold">{r.simulation ? "Dry run" : "Real"}</td><td>{r.action}, {r.target}</td><td>{r.incidentTitle}</td><td>{RUN_WORD[r.state]}{r.error && `: ${r.error}`}</td><td className="text-ui-ink2 [overflow-wrap:anywhere]">{r.operator}<span className="block">Approved by {r.approvedBy ?? "nobody"}</span></td><td>{r.simulation ? "–" : r.verification ? <State state={r.verification} /> : "Not checked"}</td></tr>)}
        </Table></div>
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
  const card = (q: Request) => <RequestCard key={q.id} q={q} base={base} orgId={orgId} can={can} me={me} busy={busy} now={now} onAct={act} />;
  return (
    <div className="grid gap-4 [&>*]:min-w-0">
      {!can("investigate") && <p className="text-[15px]">Your role{role ? ` (${role})` : ""} can read this, but not request, approve or execute.</p>}
      {busy && <p role="status" className="text-[15px] font-semibold">Working…</p>}
      {error && <p role="alert" className="rounded-xl border border-ui-bad bg-ui-panel px-4 py-3 text-[15px] font-semibold">{error}</p>}
      {done && <p role="status" className="rounded-xl bg-[var(--color-success-muted)] px-4 py-3 text-[15px] font-semibold text-[var(--color-on-success-muted)]">{done}</p>}
      {!view && !error && <Empty title="Loading…" />}
      {view && <>
        {view.requests.length > 0 && (
          <section aria-label="Requested actions">
            <h2 className="mb-3 text-[17px] font-semibold">Requested actions ({view.requests.length})</h2>
            <ul className="grid gap-4 [&>*]:min-w-0">{open.map(card)}</ul>
            {closed.length > 0 && <details className="mt-4"><summary className="w-fit cursor-pointer text-[15px] font-semibold">Rejected and cancelled ({closed.length})</summary><ul className="mt-3 grid gap-4 [&>*]:min-w-0">{closed.map(card)}</ul></details>}
          </section>
        )}
        <Card title={`Recommendations (${view.recommendations.length})`} note={<>AEGIS recommends with fixed rules, a person decides, and only the telemetry can show a recovery. <b>{view.executor.connected ? "The test shop is connected." : "Dry runs only."}</b> {view.executor.reason}</>} aria-label="Recommendations">
          {view.blockedBy && <p role="note" className="mb-4 rounded-lg bg-ui-well px-4 py-3 text-[15px] leading-relaxed">{view.blockedBy}{view.blockedBy.includes("confirm the cause") && <> <Link href="/workbench/approval" className="font-semibold underline">Go to the approval</Link></>}</p>}
          {view.insufficient && <div className="text-[15px] leading-relaxed"><p>{view.insufficient.text}</p>{view.insufficient.missing.length > 0 && <ul className="mt-2 list-disc space-y-1.5 pl-5">{view.insufficient.missing.map((m) => <li key={m.text}>{m.text} <span className={muted}>{m.wouldHelp}</span></li>)}</ul>}</div>}
          <ul className="grid gap-4 lg:grid-cols-2">{view.recommendations.map((r) => <Suggestion key={r.sha256} r={r} view={view} incidentId={incidentId} canAsk={can("investigate")} busy={busy} onAct={act} />)}</ul>
          {!view.requests.length && <p className={`mt-4 text-[15px] ${muted}`}>No action was requested for this incident.</p>}
        </Card>
        <History api={api} tick={`${view.requests.map((q) => q.revision).join()}-${view.requests.flatMap((q) => [...q.dryRuns, ...q.verifications]).length}`} />
      </>}
    </div>
  );
}
