"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { EmptyState } from "@astryxdesign/core/EmptyState";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { hrefOf, type PageId } from "../workbench/pages";
import { makeApi } from "@/lib/api";
import type { HistoryRun, RemediationView } from "@/lib/remediation";
import { ago, type Overview, type Series } from "@/lib/telemetryView";
import { ArrowIcon } from "../app/icons";
import { RequestChart, type Mark, type Reading } from "./RequestChart";

type Incident = { id: string; title: string; alerts: string[]; source: string; createdAt?: string; severity?: string; ack?: { by: string } | null; scope?: { start: string; end: string | null; environment: string; source: string } | null };
type Tone = "good" | "warn" | "bad" | "quiet";
type Case = Incident & { state: string; tone: Tone; next: string | null; href: string; view: RemediationView | null; repairedAt: string | null };

const HOUR = 3_600_000, RANGES = [["1", "1 h"], ["6", "6 h"], ["24", "24 h"]] as const;
const TONE: Record<Tone, string> = { good: "text-ui-good", warn: "text-ui-warn", bad: "text-ui-bad", quiet: "text-ui-ink2" };
const SIGN: Record<Tone, string> = { good: "✓", warn: "!", bad: "✕", quiet: "–" };
const short = (title: string) => title.replace(/ \(\d+ alert.*\)$/, "");
const when = (iso: string) => new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const lasted = (ms: number) => { const s = Math.round(ms / 1000); return s < 90 ? `${s} s` : s < 5400 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${(s / 3600).toFixed(1)} h`; };

/** Where an incident stands and what a person has to do next: read from the saved decisions, never guessed. */
function stand(i: Incident, view: RemediationView | null, runs: number): Case {
  const make = (state: string, tone: Tone, next: string | null, page: PageId = "incident", repairedAt: string | null = null): Case => ({ ...i, state, tone, next, href: `${hrefOf(page)}?incident=${encodeURIComponent(i.id)}`, view, repairedAt });
  if (!i.scope && runs) return make("Investigated", "quiet", null, "investigation"); // reported as text: there is no repair to follow
  if (!view?.investigationId) return make("Not investigated", "bad", "Run the investigation");
  const last = view.requests.at(-1), check = last?.verifications.at(-1)?.verdict;
  if (last?.state === "pending") return make("Waits for an approval", "warn", "Approve or reject the action", "remediation");
  if (last?.state === "approved") return make("Approved, not executed", "warn", "Execute the action", "remediation");
  if (last?.state === "executing") return make("Repair is running", "warn", null, "remediation");
  if (check === "recovered") return make("Recovered", "good", null, "remediation", last?.execution?.endedAt ?? null);
  if (last?.execution) return make(check ? "Not recovered" : "Recovery not checked", check ? "bad" : "warn", check ? "Choose another action" : "Check the recovery", "remediation");
  if (view.diagnosis === "confirmed" || view.diagnosis === "corrected") return make("Cause confirmed", "warn", "Choose an action", "remediation");
  return make("Cause needs a review", "warn", "Confirm, correct or reject the cause", "approval");
}

/** Requests per second of one service, answered and failed (server errors), from its own counters. */
function readings(series: Series[], service: string): Reading[] {
  const all = new Map<number, Reading>();
  for (const s of series.filter((x) => x.service === service)) {
    const bad = Number(s.labels.status_code) >= 500;
    for (const p of s.points) { if (p.value === null) continue; const t = Date.parse(p.at), r = all.get(t) ?? { t, ok: 0, failed: 0 }; r[bad ? "failed" : "ok"] += p.value; all.set(t, r); }
  }
  return [...all.values()].sort((a, b) => a.t - b.t);
}

function Panel({ title, note, action, children, className = "" }: { title: string; note?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section aria-label={title} className={`panel min-w-0 ${className}`}>
      <header className="flex items-center justify-between gap-x-4 gap-y-2 px-5 pb-3 pt-4 max-sm:flex-wrap"><div className="min-w-0"><h2 className="text-[15px] font-semibold">{title}</h2>{note && <p className="text-[13px] text-ui-ink2">{note}</p>}</div>{action}</header>
      {children}
    </section>
  );
}
const Failed = ({ text }: { text: string }) => <p role="alert" className="px-5 pb-5 text-sm text-ui-bad">{text}</p>;
const Lines = ({ n }: { n: number }) => <div role="status" aria-label="Loading" className="space-y-3 px-5 pb-5">{Array.from({ length: n }, (_, i) => <Skeleton key={i} height={18} width={`${92 - i * 9}%`} />)}</div>;

function Figure({ name, value, text, tone }: { name: string; value: string | null; text: string; tone?: Tone }) {
  return (
    <div className="min-w-0 border-ui-line px-5 py-4 max-lg:[&:nth-child(even)]:border-l max-lg:[&:nth-child(n+3)]:border-t lg:[&:not(:first-child)]:border-l">
      <dt className="text-[13px] font-medium text-ui-ink2">{name}</dt>
      {value === null ? <dd className="mt-2"><Skeleton height={26} width={90} /></dd> : <dd className={`figure font-display mt-1 text-[1.75rem] leading-none tracking-[-0.02em] ${tone ? TONE[tone] : ""}`}>{value}</dd>}
      <dd className="mt-1.5 text-[13px] leading-snug text-ui-ink2">{text}</dd>
    </div>
  );
}

export function OpsDashboard({ orgId }: { orgId: string | null }) {
  const api = useMemo(() => makeApi(orgId), [orgId]);
  const [cases, setCases] = useState<Case[] | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [history, setHistory] = useState<HistoryRun[] | null>(null);
  const [series, setSeries] = useState<{ key: string; rows: Series[] } | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [hours, setHours] = useState("1");
  const [chosen, setChosen] = useState("");

  useEffect(() => {
    let live = true;
    const fail = (part: string) => (e: Error) => { if (live) setErrors((x) => ({ ...x, [part]: e.message })); };
    api.get("/api/investigate").then(async (d: { incidents: Incident[] }) => {
      const own = d.incidents.filter((i) => i.source === "submitted").slice(0, 6);
      const more = await Promise.all(own.map((i) => api.get(`/api/incidents/${encodeURIComponent(i.id)}/${i.scope ? "remediation" : "runs"}`).catch(() => null)));
      if (live) setCases(own.map((i, n) => stand(i, i.scope ? (more[n] as RemediationView | null) : null, i.scope ? 0 : ((more[n] as { runs: unknown[] } | null)?.runs.length ?? 0))));
    }).catch(fail("cases"));
    api.get("/api/telemetry/overview").then((d) => { if (live) setOverview(d); }, fail("overview"));
    api.get("/api/orgs/remediation-history").then((d) => { if (live) setHistory(d.runs); }, fail("history"));
    return () => { live = false; };
  }, [api]);

  // The window ends at the newest reading: a shop that is switched off still shows its last hour, and the page says when that was.
  const newest = overview ? Math.max(0, ...overview.services.flatMap((s) => (s.kinds.metric ? [Date.parse(s.kinds.metric.lastEventAt ?? s.kinds.metric.lastReceivedAt)] : []))) : 0;
  const to = newest, from = to - Number(hours) * HOUR, key = `${from}-${to}`;
  useEffect(() => {
    if (!to) return;
    let live = true;
    const q = new URLSearchParams({ start: new Date(from).toISOString(), end: new Date(to + 1000).toISOString(), name: "http_requests_total" });
    api.get(`/api/telemetry/metrics?${q}`).then((d) => { if (live) setSeries({ key, rows: d.series }); }, (e) => { if (live) setErrors((x) => ({ ...x, series: (e as Error).message })); });
    return () => { live = false; };
  }, [api, from, to, key]);

  const services = [...new Set(series?.rows.map((s) => s.service))].sort();
  const reported = cases?.[0]?.alerts[0]?.split(":")[0] ?? "", service = services.includes(chosen) ? chosen : services.includes(reported) ? reported : services[0] ?? "";
  const ready = series?.key === key, points = ready && service ? readings(series.rows, service) : [];
  const sum = points.reduce((a, p) => ({ ok: a.ok + p.ok, failed: a.failed + p.failed }), { ok: 0, failed: 0 }), all = sum.ok + sum.failed;
  const open = cases?.filter((c) => c.tone === "warn" || c.tone === "bad") ?? [], todo = open.filter((c) => c.next);
  const repaired = cases?.find((c) => c.repairedAt && c.createdAt);
  const silent = newest > 0 && Date.now() - newest > 5 * 60_000;

  const marks: Mark[] = [], bands: { from: number; to: number }[] = [];
  for (const c of cases ?? []) {
    const release = c.view?.recommendations.find((r) => r.release)?.release;
    if (release) marks.push({ t: Date.parse(release.at), text: `${release.service} ${release.version} live`, tone: "ink" });
    if (c.repairedAt) marks.push({ t: Date.parse(c.repairedAt), text: "Taken back", tone: "good" });
    if (c.scope) bands.push({ from: Date.parse(c.scope.start), to: c.repairedAt ? Date.parse(c.repairedAt) : c.scope.end ? Date.parse(c.scope.end) : to });
  }

  return (
    <div className="space-y-4">
      <dl className="panel grid grid-cols-2 lg:grid-cols-4">
        <Figure name="Open incidents" value={cases || errors.cases ? String(open.length) : null} tone={open.length ? "bad" : undefined} text={!cases ? "" : open.length ? `${open.filter((c) => c.severity === "critical").length} critical, of ${cases.length} in all` : `${cases.length} in all, every one is closed`} />
        <Figure name="Waits for a person" value={cases || errors.cases ? String(todo.length) : null} tone={todo.length ? "warn" : undefined} text={todo[0] ? `Next: ${todo[0].next!.toLowerCase()}` : "No decision is open"} />
        <Figure name={`Failed requests, ${service || "entry service"}`} value={ready || errors.series || (overview && !newest) ? all ? `${((sum.failed / all) * 100).toFixed(1)}%` : "No data" : null} tone={all && sum.failed / all > 0.05 ? "bad" : undefined} text={all ? `in the last ${hours === "1" ? "hour" : `${hours} hours`} of data` : "Connect a service to see this"} />
        <Figure name="From alert to repair" value={cases || errors.cases ? repaired ? lasted(Date.parse(repaired.repairedAt!) - Date.parse(repaired.createdAt!)) : "None yet" : null} text={repaired ? `${short(repaired.title)}, ${when(repaired.createdAt!)}` : "Shown after the first checked recovery"} />
      </dl>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <Panel title="Requests per second" note={newest ? silent ? `No new data since ${when(new Date(newest).toISOString())}. This is the last ${hours === "1" ? "hour" : `${hours} hours`} before that.` : `Up to ${when(new Date(newest).toISOString())}` : undefined}
          action={(
            <div className="flex flex-wrap items-center gap-2">
              {services.length > 1 && <select aria-label="Service in the chart" value={service} onChange={(e) => setChosen(e.target.value)} className="h-8 rounded-lg border border-ui-line2 bg-ui-field px-2 text-[13px] font-medium">{services.map((s) => <option key={s}>{s}</option>)}</select>}
              <SegmentedControl label="Time range" size="sm" value={hours} onChange={setHours}>{RANGES.map(([v, l]) => <SegmentedControlItem key={v} value={v} label={l} />)}</SegmentedControl>
            </div>
          )}>
          {errors.series || errors.overview ? <Failed text={errors.series ?? errors.overview} /> : overview && !newest ? (
            <div className="px-5 pb-8"><EmptyState title="No telemetry yet" description="Connect an OpenTelemetry Collector. The first requests appear here within a minute." actions={<Link href="/telemetry" className="btn-secondary">Connect a service</Link>} /></div>
          ) : !ready ? <div className="px-5 pb-5" role="status" aria-label="Loading"><Skeleton height={268} /></div> : !points.length ? <p className="px-5 pb-8 text-sm text-ui-ink2">No requests were counted in this time.</p> : (
            <div className="px-4 pb-4">
              <RequestChart points={points} from={from} to={to} marks={marks} bands={bands} name={service} />
              <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 pl-1 text-[13px] text-ui-ink2" aria-label="Legend">
                <li className="flex items-center gap-2"><span aria-hidden="true" className="h-0.5 w-4 bg-ui-ink" />Answered</li><li className="flex items-center gap-2"><span aria-hidden="true" className="h-0.5 w-4 bg-[var(--color-error)]" />Failed with a server error</li><li className="flex items-center gap-2"><span aria-hidden="true" className="h-3 w-4 rounded-[2px] bg-[var(--color-error-muted)]" />Incident</li>
              </ul>
              <details className="mt-3 pl-1 text-[13px]"><summary className="w-fit cursor-pointer font-medium">The same as a table</summary>
                <div className="mt-2 max-h-56 overflow-auto"><table className="figure w-full max-w-md text-left"><thead className="text-ui-ink2"><tr><th scope="col" className="py-1 font-medium">Time</th><th scope="col" className="py-1 font-medium">Answered</th><th scope="col" className="py-1 font-medium">Failed</th></tr></thead><tbody>{points.filter((_, i) => i % 6 === 0).reverse().map((p) => <tr key={p.t} className="border-t border-ui-line"><td className="py-1">{new Date(p.t).toLocaleTimeString()}</td><td>{p.ok.toFixed(2)}</td><td>{p.failed.toFixed(2)}</td></tr>)}</tbody></table></div></details>
            </div>
          )}
        </Panel>

        <Panel title="Needs you" className="flex flex-col">
          {errors.cases ? <Failed text={errors.cases} /> : !cases ? <Lines n={4} /> : todo.length ? (
            <><ul className="border-t border-ui-line">{todo.slice(0, 4).map((c) => (
              <li key={c.id}><Link href={c.href} className="group flex items-start gap-3 border-b border-ui-line px-5 py-3 hover:bg-ui-hover"><span className="min-w-0 flex-1"><span className="block text-sm font-semibold">{c.next}</span><span className="mt-0.5 block text-[13px] text-ui-ink2">{short(c.title)}, {when(c.createdAt!)}</span></span><span className="mt-0.5 text-ui-ink2 group-hover:text-ui-ink"><ArrowIcon /></span></Link></li>
            ))}</ul>{todo.length > 4 && <p className="px-5 py-3 text-[13px] text-ui-ink2">And {todo.length - 4} more in the table below.</p>}</>
          ) : <div className="flex flex-1 flex-col justify-center border-t border-ui-line px-5 py-8 text-center"><p className="font-semibold">Nothing waits for you</p><p className="mx-auto mt-1 max-w-[26ch] text-[13px] leading-relaxed text-ui-ink2">{cases.length ? "Every incident has its decision, and every repair was checked with new telemetry." : "A new incident appears here with the next step."}</p></div>}
        </Panel>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
        <Panel title="Incidents" note="Of your company. Samples are in the workbench." action={<Link href="/workbench" className="btn-secondary shrink-0">All incidents</Link>}>
          {errors.cases ? <Failed text={errors.cases} /> : !cases ? <Lines n={3} /> : !cases.length ? <div className="px-5 pb-8"><EmptyState title="No incident so far" description="AEGIS opens one when an alert arrives, or you report one yourself in the workbench." /></div> : (
            <div className="overflow-x-auto border-t border-ui-line" tabIndex={0} role="region" aria-label="Incidents, scrolls sideways">
              <table className="w-full min-w-[40rem] text-left text-sm">
                <thead className="bg-ui-well text-[13px] text-ui-ink2"><tr>{["Incident", "Severity", "State", "Opened", ""].map((h, n) => <th key={n} scope="col" className="px-5 py-2 font-medium">{h || <span className="sr-only">Open</span>}</th>)}</tr></thead>
                <tbody>{cases.map((c) => (
                  <tr key={c.id} className="border-t border-ui-line hover:bg-ui-hover">
                    <th scope="row" className="max-w-[24rem] px-5 py-3 font-semibold"><Link href={c.href} className="hover:underline">{short(c.title)}</Link><span className="block truncate text-[13px] font-normal text-ui-ink2" title={c.alerts[0]}>{c.alerts[0]}</span></th>
                    <td className="px-5 py-3">{c.severity ? <span className={c.severity === "critical" ? "font-semibold text-ui-bad" : ""}>{c.severity[0].toUpperCase() + c.severity.slice(1)}</span> : "Not given"}</td>
                    <td className={`whitespace-nowrap px-5 py-3 font-semibold ${TONE[c.tone]}`}><span aria-hidden="true" className="mr-1.5">{SIGN[c.tone]}</span>{c.state}</td>
                    <td className="figure whitespace-nowrap px-5 py-3 text-ui-ink2">{when(c.createdAt!)}</td>
                    <td className="px-3 py-3 text-right"><Link href={c.href} aria-label={`Open: ${short(c.title)}, ${when(c.createdAt!)}`} className="inline-flex rounded-md p-1.5 text-ui-ink2 hover:bg-ui-hover hover:text-ui-ink"><ArrowIcon /></Link></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Panel>

        <Panel title="Services" note={overview?.connections[0] ? `Environment ${[...new Set(overview.connections.map((c) => c.environment))].join(", ")}` : undefined} action={<Link href="/telemetry" className="shrink-0 text-sm font-semibold underline underline-offset-4 hover:decoration-2">Telemetry</Link>}>
          {errors.overview ? <Failed text={errors.overview} /> : !overview ? <Lines n={4} /> : !overview.services.length ? <p className="px-5 pb-6 text-sm text-ui-ink2">No service sent anything yet.</p> : (
            <ul className="border-t border-ui-line">{overview.services.map((s) => {
              const r = ready ? readings(series.rows, s.service) : [], bad = r.reduce((n, p) => n + p.failed, 0), n = r.reduce((a, p) => a + p.ok + p.failed, 0), share = n ? (bad / n) * 100 : null;
              const last = Object.values(s.kinds).map((k) => k.lastEventAt ?? k.lastReceivedAt).sort().at(-1);
              return (
                <li key={s.connectionId + s.service} className="flex items-baseline justify-between gap-3 border-b border-ui-line px-5 py-2.5 last:border-0">
                  <span className="min-w-0"><span className="block truncate text-sm font-semibold">{s.service}</span><span className="block text-[13px] text-ui-ink2">{last ? `Last data ${ago(last, Date.now())}` : "No data"}</span></span>
                  <span className={`figure shrink-0 text-sm font-semibold ${share ? "text-ui-bad" : ""}`}>{share === null ? <span className="font-normal text-ui-ink2">No requests</span> : `${share.toFixed(1)}% failed`}</span>
                </li>
              );
            })}</ul>
          )}
        </Panel>
      </div>

      <Panel title="Repairs" note="Every dry run and every real action, with the check of the recovery.">
        {errors.history ? <Failed text={errors.history} /> : !history ? <Lines n={3} /> : !history.length ? <p className="px-5 pb-6 text-sm text-ui-ink2">There was no dry run and no execution yet.</p> : (
          <div className="overflow-x-auto border-t border-ui-line" tabIndex={0} role="region" aria-label="Repairs, scrolls sideways">
            <table className="w-full min-w-[44rem] text-left text-sm">
              <thead className="bg-ui-well text-[13px] text-ui-ink2"><tr>{["Time", "Action", "Kind", "Result", "Approved by", "Recovery"].map((h) => <th key={h} scope="col" className="px-5 py-2 font-medium">{h}</th>)}</tr></thead>
              <tbody>{history.slice(0, 6).map((h) => (
                <tr key={h.id} className="border-t border-ui-line">
                  <td className="figure whitespace-nowrap px-5 py-2.5 text-ui-ink2">{when(h.startedAt)}</td>
                  <th scope="row" className="px-5 py-2.5 font-semibold">{h.action.replace(/-/g, " ")}, {h.target}</th>
                  <td className="px-5 py-2.5">{h.simulation ? "Dry run" : "Real"}</td>
                  <td className="px-5 py-2.5">{h.state}</td>
                  <td className="max-w-[14rem] truncate px-5 py-2.5 text-ui-ink2" title={h.approvedBy ?? ""}>{h.approvedBy ?? "Nobody"}</td>
                  <td className={`whitespace-nowrap px-5 py-2.5 font-semibold ${h.verification === "recovered" ? "text-ui-good" : "text-ui-ink2"}`}>{h.verification === "recovered" ? "✓ Recovered" : h.simulation ? "Nothing was changed" : h.verification ?? "Not checked"}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
