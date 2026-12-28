"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { makeApi } from "@/lib/api";
import { copyText } from "@/lib/copy";
import { ago, bar, day, mb, ms, RANGES, REASONS, short, time, toParams, type Filters, type Log, type Metric, type Overview, type Rec, type Series, type Source, type Trace, type TraceRow } from "@/lib/telemetryView";
import { utc } from "@/lib/workbenchView";
import { EvidenceStorage } from "./EvidenceStorage";
import { MetricChart } from "./MetricChart";

type Api = ReturnType<typeof makeApi>;
const field = "min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus disabled:opacity-60";
const small = "!px-4 !py-2 text-[13px] disabled:opacity-60";
const muted = "text-ui-ink2";
const TABS = [["health", "Health"], ["logs", "Logs"], ["metrics", "Metrics"], ["traces", "Traces"], ["connections", "Connections"]] as const;
type Tab = (typeof TABS)[number][0];
const SOURCE: Record<Source, string> = { live: "Real data", synthetic: "Test data", historical: "Older test data" };

export function SourceBadge({ s }: { s: Source }) {
  const look = { live: "bg-ui-inv text-ui-oninv", synthetic: "bg-ui-well", historical: "border-dashed" }[s];
  return <span className={`rounded-md border border-ui-line2 px-2 py-0.5 text-[11px] font-bold ${look}`}>{SOURCE[s]}</span>;
}

/** Loads an address again whenever it changes. A slow old answer never replaces a newer one. */
export function useLoad<T>(api: Api, url: string | null, tick: number) {
  const [state, set] = useState<{ url: string | null; data: T | null; error: string }>({ url: null, data: null, error: "" });
  useEffect(() => {
    if (!url) return;
    let current = true;
    api.get(url).then((data) => current && set({ url, data, error: "" }), (e) => current && set({ url, data: null, error: (e as Error).message }));
    return () => { current = false; };
  }, [api, url, tick]);
  return { data: state.url === url ? state.data : null, error: state.url === url ? state.error : "", loading: !!url && state.url !== url };
}

function Status({ loading, error, empty }: { loading: boolean; error: string; empty?: string | false | null }) {
  if (error) return <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">{error}</p>;
  if (loading) return <p role="status" className="text-sm">Loading…</p>;
  return empty ? <p className={`panel px-4 py-6 text-center text-sm ${muted}`}>{empty}</p> : null;
}

export function Telemetry({ orgId, intake }: { orgId?: string | null; intake: string }) {
  const api = useMemo(() => makeApi(orgId), [orgId]);
  const [tab, setTab] = useState<Tab>("health");
  const [tick, setTick] = useState(0);
  const [f, setF] = useState<Filters>({ range: "60", from: "", to: "", service: "", environment: "", source: "" });
  const [traceId, setTraceId] = useState("");
  const [opened, setOpened] = useState<number | null>(null);
  const { data: o, error, loading } = useLoad<Overview>(api, "/api/telemetry/overview", tick);
  const [kept, setKept] = useState<Overview | null>(null);
  useEffect(() => { if (o) setKept(o); }, [o]);
  const view = o ?? kept;
  const refresh = useCallback(() => setTick((t) => t + 1), []);

  const services = [...new Set(view?.services.map((s) => s.service))].sort();
  const environments = [...new Set(view?.connections.map((c) => c.environment))].sort();
  const sources = new Set(view?.connections.filter((c) => c.lastReceivedAt && (!f.environment || c.environment === f.environment)).map((c) => c.source));
  const openTrace = (id: string) => { setTraceId(id); setTab("traces"); };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label="Telemetry" className="flex max-w-full flex-wrap gap-1 rounded-2xl border border-ui-line bg-ui-panel p-1">
          {TABS.map(([id, label]) => (
            <button key={id} type="button" role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls="telemetry-panel" onClick={() => setTab(id)}
              className={`min-h-11 rounded-xl px-4 text-sm font-semibold transition-colors ${tab === id ? "bg-ui-inv text-ui-oninv" : "hover:bg-ui-hover"}`}>{label}</button>
          ))}
        </div>
        <button type="button" onClick={refresh} className={`btn-secondary ${small}`}>Refresh</button>
      </div>

      {tab !== "health" && tab !== "connections" && !(tab === "traces" && traceId) && (
        <div className="panel flex flex-wrap items-end gap-3 p-4 text-[13px] font-semibold">
          <label>Time<br /><select className={`${field} mt-1`} value={f.range} onChange={(e) => setF({ ...f, range: e.target.value })}>{RANGES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
          {f.range === "custom" && (["from", "to"] as const).map((k) => <label key={k}>{k === "from" ? "From" : "To"}<br /><input type="datetime-local" className={`${field} mt-1`} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>)}
          <label>Service<br /><select className={`${field} mt-1`} value={f.service} onChange={(e) => setF({ ...f, service: e.target.value })}><option value="">All</option>{services.map((s) => <option key={s}>{s}</option>)}</select></label>
          <label>Environment<br /><select className={`${field} mt-1`} value={f.environment} onChange={(e) => setF({ ...f, environment: e.target.value })}><option value="">All</option>{environments.map((s) => <option key={s}>{s}</option>)}</select></label>
          <label>Kind of data<br /><select className={`${field} mt-1`} value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}><option value="">All</option>{view && Object.entries(view.classes).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        </div>
      )}

      {sources.size > 0 && !sources.has("live") && <p role="note" className="rounded-xl border border-ui-line bg-ui-panel px-4 py-2.5 text-sm"><b>No live infrastructure data.</b> Everything here is {[...sources].map((s) => (s === "synthetic" ? "synthetic demonstration data" : "historical test data")).join(" or ")}.</p>}
      {!view && <Status loading={loading} error={error} />}
      {view && error && <Status loading={false} error={error} />}

      {view && (
        <div role="tabpanel" id="telemetry-panel" aria-labelledby={`tab-${tab}`}>
          {tab === "health" && <div className="mb-5"><EvidenceStorage api={api} tick={tick} /></div>}
          {tab === "health" && <Health o={view} onConnect={() => setTab("connections")} />}
          {tab === "logs" && <Logs api={api} f={f} tick={tick} onTrace={openTrace} onOpen={setOpened} />}
          {tab === "metrics" && <Metrics api={api} f={f} tick={tick} />}
          {tab === "traces" && (traceId ? <TraceView api={api} id={traceId} tick={tick} onBack={() => setTraceId("")} onOpen={setOpened} /> : <Traces api={api} f={f} tick={tick} onTrace={setTraceId} />)}
          {tab === "connections" && <Connections api={api} o={view} intake={intake} onChange={refresh} />}
        </div>
      )}
      {opened !== null && <Original api={api} id={opened} onClose={() => setOpened(null)} />}
    </div>
  );
}

// ---------- health ----------

function Health({ o, onConnect }: { o: Overview; onConnect: () => void }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { setNow(Date.now()); const t = setInterval(() => setNow(Date.now()), 5000); return () => clearInterval(t); }, [o]);
  const by = new Map(o.connections.map((c) => [c.id, c]));
  if (!o.connections.length) return (
    <section className="panel p-8 text-center"><h2 className="font-display text-xl">Nothing is connected yet</h2>
      <p className={`mx-auto mt-2 max-w-md text-sm ${muted}`}>Your app can send AEGIS its messages (logs), numbers (metrics) and the path of its requests (traces). The set-up page shows how.</p>
      <div className="mt-4 flex flex-wrap justify-center gap-2"><a href="/start" className={`btn-primary ${small}`}>Connect your app</a><button type="button" onClick={onConnect} className={`btn-secondary ${small}`}>Do it by hand</button></div></section>
  );
  const text = { receiving: "Receiving", silent: "Silent for more than 5 minutes", waiting: "Waiting for first data", revoked: "Key revoked" };
  return (
    <div className="space-y-5">
      {o.full && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">The storage of this company is full. New telemetry is refused until the oldest records are {o.limits.days} days old and make room.</p>}
      {!o.full && o.sharedFull && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">The telemetry storage of this AEGIS installation is full. New telemetry is refused until old records make room.</p>}
      {o.cleaning.failed && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">Old telemetry could not be deleted at the last try. AEGIS tries again by itself.</p>}
      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Connections">
        {o.connections.filter((c) => c.status !== "revoked" || c.lastReceivedAt).map((c) => (
          <div key={c.id} className="panel p-5 text-sm">
            <div className="flex items-start justify-between gap-2"><b className="break-words">{c.name}</b><SourceBadge s={c.source} /></div>
            <p className={`mt-1 text-xs ${muted}`}>Environment: {c.environment}</p>
            <p className="mt-3 font-semibold">{c.status === "receiving" ? "● " : "○ "}{text[c.status]}</p>
            <p className={`text-xs ${muted}`}>Last received: {c.lastReceivedAt ? `${ago(c.lastReceivedAt, now)} (${day(c.lastReceivedAt)})` : "never"}</p>
          </div>
        ))}
      </section>
      <section className="panel overflow-x-auto p-6" aria-labelledby="svc">
        <h2 id="svc" className="font-display text-xl">Services ({o.services.length})</h2>
        {o.services.length > 0 && <table className="mt-3 w-full min-w-[640px] text-left text-sm">
          <thead className={`text-xs ${muted}`}><tr><th scope="col" className="py-2">Service</th><th scope="col">Environment</th><th scope="col">Health</th><th scope="col">Logs</th><th scope="col">Metric points</th><th scope="col">Spans</th></tr></thead>
          <tbody className="divide-y divide-ui-line">{o.services.map((s) => (
            <tr key={s.connectionId + s.service}><th scope="row" className="py-2.5 pr-3">{s.service}</th><td>{by.get(s.connectionId)?.environment}</td><td>{s.up === null ? "Not measured" : s.up ? "● Up" : <b>✕ Down</b>}</td>
              {(["log", "metric", "span"] as const).map((k) => { const x = s.kinds[k]; return <td key={k}>{x ? <>{x.stored.toLocaleString("en")}<span className={`block text-xs ${muted}`}>{ago(x.lastReceivedAt, now)}{x.duplicates > 0 && `, ${x.duplicates} repeated`}</span></> : <span className={muted}>none</span>}</td>; })}</tr>
          ))}</tbody></table>}
      </section>
      <section className="panel p-6" aria-labelledby="fail">
        <h2 id="fail" className="font-display text-xl">Refused in the last 24 hours</h2>
        {!o.failures.length && <p className={`mt-2 text-sm ${muted}`}>Nothing was refused.</p>}
        <ul className="mt-2 divide-y divide-ui-line text-sm">{o.failures.map((x) => (
          <li key={x.connectionId + x.kind + x.reason} className="py-2.5"><b>{x.count.toLocaleString("en")} ×</b> {REASONS[x.reason] ?? x.reason} <span className={muted}>({x.kind}, {by.get(x.connectionId)?.name}, {ago(x.lastAt, now)})</span>
            {x.example && <details className="mt-1 text-xs"><summary className="cursor-pointer font-semibold">Example</summary><pre className="telemetry-viewer mt-2 overflow-x-auto whitespace-pre-wrap break-all p-3">{x.example}</pre></details>}</li>
        ))}</ul>
      </section>
      <p className={`text-xs ${muted}`}>Stored: {o.usage.records.toLocaleString("en")} of {o.limits.records.toLocaleString("en")} records, {mb(o.usage.bytes)} of {mb(o.limits.bytes)}. Telemetry is deleted {o.limits.days} days after it arrived.</p>
    </div>
  );
}

// ---------- logs ----------

const LEVELS: [string, string][] = [["", "All"], ["CRITICAL", "Critical"], ["ERROR", "Error"], ["WARNING", "Warning"], ["INFO", "Info"], ["DEBUG", "Debug"], ["ERROR,CRITICAL", "Error and critical"], ["UNSET", "No level sent"]];

function LogLine({ r, onTrace, onOpen }: { r: Log; onTrace?: (id: string) => void; onOpen: (id: number) => void }) {
  const hot = r.level === "ERROR" || r.level === "CRITICAL";
  const stack = r.attributes["exception.stacktrace"];
  return (
    <li className="border-b border-[rgba(236,232,220,0.12)] px-4 py-2 text-xs">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <time dateTime={r.at} title={day(r.at)} className="opacity-70">{time(r.at)}</time>
        <span className={`w-16 font-bold ${hot ? "hl" : ""}`}>{r.level}</span><span className="font-bold">{r.service}</span>
        <span className="min-w-[12rem] flex-1 whitespace-pre-wrap break-words">{r.text}</span>
        <span className="opacity-70">{r.environment} · {SOURCE[r.source]}</span>
        {r.traceId && onTrace && <button type="button" className="underline" onClick={() => onTrace(r.traceId!)}>trace</button>}
        <button type="button" className="underline" onClick={() => onOpen(r.id)}>original</button>
      </div>
      {r.issues.length > 0 && <p className="mt-1 opacity-70">Changed on arrival: {r.issues.join(", ").replaceAll("_", " ")}</p>}
      {typeof stack === "string" && <details className="mt-1"><summary className="cursor-pointer">Exception: {String(r.attributes["exception.type"] ?? "")}</summary><pre className="mt-1 overflow-x-auto whitespace-pre-wrap">{stack}</pre></details>}
    </li>
  );
}

function SearchBox({ label, onSearch }: { label: string; onSearch: (q: string) => void }) {
  const [text, setText] = useState("");
  return (
    <form role="search" className="flex items-end gap-2 text-xs font-semibold" onSubmit={(e) => { e.preventDefault(); onSearch(text.trim()); }}>
      <label>{label}<br /><input type="search" maxLength={200} value={text} onChange={(e) => { setText(e.target.value); if (!e.target.value) onSearch(""); }} className={`${field} mt-1 w-64 max-w-full`} /></label>
      <button type="submit" className={`btn-ink ${small}`}>Search</button>
    </form>
  );
}

function Logs({ api, f, tick, onTrace, onOpen }: { api: Api; f: Filters; tick: number; onTrace: (id: string) => void; onOpen: (id: number) => void }) {
  const [level, setLevel] = useState("");
  const [q, setQ] = useState("");
  const params = toParams(f, { level, q });
  const url = params && `/api/telemetry/logs?${params}`;
  const { data, error, loading } = useLoad<{ logs: Log[]; next: string | null }>(api, url, tick);
  const [more, setMore] = useState<{ base: typeof data; logs: Log[]; next: string | null; error: string } | null>(null);
  const extra = more && more.base === data ? more : null; // further pages belong to one result only
  const rows = [...(data?.logs ?? []), ...(extra?.logs ?? [])];
  const next = extra ? extra.next : data?.next;
  async function load() {
    try {
      const r = await api.get(`${url}&before=${encodeURIComponent(next!)}`);
      setMore({ base: data, logs: [...(extra?.logs ?? []), ...r.logs], next: r.next, error: "" });
    } catch (e) {
      setMore({ base: data, logs: extra?.logs ?? [], next: next!, error: (e as Error).message });
    }
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-xs font-semibold">Level<br /><select className={`${field} mt-1`} value={level} onChange={(e) => setLevel(e.target.value)}>{LEVELS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <SearchBox label="Search in text and attributes" onSearch={setQ} />
      </div>
      <Status loading={loading} error={error} empty={!params ? "Choose both times." : data && !rows.length && "No logs match these filters."} />
      {rows.length > 0 && <><ul className="telemetry-viewer overflow-hidden" aria-label="Logs, newest first">{rows.map((r) => <LogLine key={r.id} r={r} onTrace={onTrace} onOpen={onOpen} />)}</ul>
        <div className="flex items-center gap-3 text-xs"><span className={muted}>{rows.length} lines, newest first</span>{next && <button type="button" onClick={load} className={`btn-secondary ${small}`}>Show older</button>}</div>
        {extra?.error && <Status loading={false} error={extra.error} />}</>}
    </div>
  );
}

// ---------- metrics ----------

function Metrics({ api, f, tick }: { api: Api; f: Filters; tick: number }) {
  const [name, setName] = useState("");
  const params = toParams(f);
  const list = useLoad<{ metrics: Metric[] }>(api, params && `/api/telemetry/metrics?${params}`, tick);
  const names = list.data?.metrics ?? [];
  const [known, setKnown] = useState<Metric[]>([]);
  useEffect(() => { if (list.data) setKnown(list.data.metrics); }, [list.data]);
  const shown = name || known.find((m) => m.name === "http_requests_total")?.name || known[0]?.name || "";
  const { data, error, loading } = useLoad<{ series: Series[]; totalSeries: number; shortened: boolean }>(api, params && shown ? `/api/telemetry/metrics?${params}&name=${encodeURIComponent(shown)}` : null, tick);
  const pts = (data?.series ?? []).flatMap((s) => s.points);
  const values = pts.flatMap((p) => [p.value, p.p95].filter((v): v is number => typeof v === "number"));
  const times = pts.map((p) => Date.parse(p.at));
  const [min, max] = [Math.min(0, ...values), Math.max(0, ...values)];
  const p95 = pts.some((p) => typeof p.p95 === "number");
  return (
    <div className="space-y-4">
      <Status loading={list.loading && !known.length} error={list.error} empty={!params ? "Choose both times." : list.data && !names.length && "No metrics match these filters."} />
      {known.length > 0 && <label className="block text-xs font-semibold">Metric<br />
        <select className={`${field} mt-1 max-w-full`} value={shown} onChange={(e) => setName(e.target.value)}>{known.map((m) => <option key={m.name + m.type + m.unit} value={m.name}>{m.name} ({m.series} series)</option>)}</select></label>}
      {shown && <Status loading={loading} error={error} empty={data && !data.series.length && "No readings of this metric in this time range."} />}
      {data && data.series.length > 0 && <section aria-label={shown}>
        <h2 className="font-display break-words text-lg">{shown}</h2>
        <p className={`text-xs ${muted}`}>Shown as {data.series[0].shownAs}{values.length > 0 && <>. All panels use the same scale, {short(min)} to {short(max)}</>}.
          {p95 && <> <span className="ml-2 inline-block w-5 border-t-2 border-ui-ink align-middle" /> average <span className="ml-2 inline-block w-5 border-t-2 border-dashed border-ui-focus align-middle" /> p95</>}</p>
        {data.shortened && <p className="mt-1 text-xs font-semibold">Not everything fits: {data.series.length} of {data.totalSeries} series are shown. Choose a service or a shorter time.</p>}
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{data.series.map((s) => <MetricChart key={s.service + s.environment + s.source + JSON.stringify(s.labels)} s={s} min={min} max={max} from={Math.min(...times)} to={Math.max(...times)} />)}</div>
      </section>}
    </div>
  );
}

// ---------- traces ----------

function Traces({ api, f, tick, onTrace }: { api: Api; f: Filters; tick: number; onTrace: (id: string) => void }) {
  const [errors, setErrors] = useState(false);
  const [q, setQ] = useState("");
  const params = toParams(f, { errors, q });
  const { data, error, loading } = useLoad<{ traces: TraceRow[] }>(api, params && `/api/telemetry/traces?${params}`, tick);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-4">
        <SearchBox label="Search in operation names" onSearch={setQ} />
        <label className="pb-2 text-sm"><input type="checkbox" checked={errors} onChange={(e) => setErrors(e.target.checked)} /> Only traces with errors</label>
      </div>
      <Status loading={loading} error={error} empty={!params ? "Choose both times." : data && !data.traces.length && "No traces match these filters."} />
      {!!data?.traces.length && <div className="panel overflow-x-auto p-4"><table className="w-full min-w-[720px] text-left text-sm">
        <thead className={`text-xs ${muted}`}><tr><th scope="col" className="py-2">Started</th><th scope="col">Operation</th><th scope="col">Services</th><th scope="col" className="pr-3">Spans</th><th scope="col" className="pr-3">Errors</th><th scope="col" className="pr-3">Duration</th><th scope="col">Data</th></tr></thead>
        <tbody className="divide-y divide-ui-line">{data.traces.map((t) => (
          <tr key={t.traceId + t.environment + t.source}><td className="py-2.5 pr-3 whitespace-nowrap">{day(t.at)}</td>
            <td className="pr-3"><button type="button" className="text-left font-bold underline" onClick={() => onTrace(t.traceId)}>{t.service}: {t.name}</button></td>
            <td className="pr-3 text-xs">{t.services.join(", ")}</td><td>{t.spans}</td><td>{t.errors ? <b>✕ {t.errors}</b> : "0"}</td><td className="whitespace-nowrap">{ms(t.durationMs)}</td><td className="text-xs">{t.environment}<br /><SourceBadge s={t.source} /></td></tr>
        ))}</tbody></table></div>}
      {data && data.traces.length >= 50 && <p className={`text-xs ${muted}`}>The 50 newest traces are shown. Choose a shorter time to see others.</p>}
    </div>
  );
}

export function TraceView({ api, id, tick, back = "All traces", onBack, onOpen }: { api: Api; id: string; tick: number; back?: string; onBack: () => void; onOpen: (id: number) => void }) {
  const { data: t, error, loading } = useLoad<Trace>(api, `/api/telemetry/traces/${id}`, tick);
  const start = Math.min(...(t?.spans ?? []).map((s) => Date.parse(s.at)));
  const total = Math.max(...(t?.spans ?? []).map((s) => Date.parse(s.at) + (s.durationMs ?? 0))) - start;
  return (
    <div className="space-y-4">
      <button type="button" onClick={onBack} className={`btn-secondary ${small}`}>{back}</button>
      <Status loading={loading} error={error} />
      {t && <>
        <p className="font-mono-ui break-all text-xs">Trace {t.traceId}</p>
        {t.shortened && <p className="text-xs font-semibold">This trace is very long. Only its beginning is shown.</p>}
        {!t.spans.length && <p className={`panel px-4 py-3 text-sm ${muted}`}>No spans of this trace arrived. Only its logs are known.</p>}
        {t.spans.length > 0 && <section className="panel overflow-x-auto p-5" aria-label="Spans"><ul className="min-w-[640px] space-y-1.5 text-xs">{t.spans.map((s) => {
          const b = bar(s, start, total);
          return (
            <li key={s.id} className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)_5rem_4rem] items-center gap-3">
              <span className="truncate" style={{ paddingLeft: Math.min(s.depth, 12) * 14 }} title={`${s.service}: ${s.name}`}>{s.status === "error" && <b>✕ </b>}<b>{s.service}</b> {s.name}{s.parentMissing && <i className={muted}> (caller not received)</i>}</span>
              <span className="relative h-4 rounded bg-ui-hover" aria-hidden="true"><span className={`absolute inset-y-0 rounded ${s.status === "error" ? "bg-ui-brand" : "bg-ui-inv"}`} style={{ left: `${b.left}%`, width: `${b.width}%` }} /></span>
              <span className="text-right">{ms(s.durationMs)}{s.status === "error" && <span className="sr-only">, error</span>}</span>
              <button type="button" className="underline" onClick={() => onOpen(s.id)}>original</button>
            </li>
          );
        })}</ul></section>}
        <section aria-label="Logs of this trace"><h2 className="font-display text-lg">Logs of this trace ({t.logs.length})</h2>
          {t.logs.length ? <ul className="telemetry-viewer mt-2 overflow-hidden">{t.logs.map((r) => <LogLine key={r.id} r={r} onOpen={onOpen} />)}</ul> : <p className={`mt-1 text-sm ${muted}`}>No log line carries this trace id.</p>}</section>
      </>}
    </div>
  );
}

// ---------- one record as received ----------

/** One stored record as it was received. */
export function Received({ api, id, gone }: { api: Api; id: number; gone?: string }) {
  const { data, error, loading } = useLoad<Rec & { received: unknown; secretsHidden: boolean }>(api, `/api/telemetry/records/${id}`, 0);
  return (
    <>
      <Status loading={loading} error={gone && error === "Not found." ? gone : error} />
      {data && <><p className={`mt-2 text-xs ${muted}`}>Happened {utc(data.at)}, arrived {utc(data.receivedAt)} (your time: {day(data.at)}). {data.secretsHidden ? "Secrets were replaced before this record was stored." : "Shown as received."}</p>
        <pre className="telemetry-viewer mt-3 overflow-x-auto whitespace-pre-wrap break-all p-4 text-xs">{JSON.stringify(data.received, null, 2)}</pre></>}
    </>
  );
}

function Original({ api, id, onClose }: { api: Api; id: number; onClose: () => void }) {
  return (
    <section role="region" aria-label="Original record" className="panel fixed inset-x-4 bottom-4 z-40 mx-auto max-h-[60vh] max-w-[900px] overflow-auto p-5 shadow-2xl">
      <div className="flex items-center justify-between gap-3"><h2 className="font-display text-lg">Original record</h2><button type="button" autoFocus onClick={onClose} className={`btn-ink ${small}`}>Close</button></div>
      <Received api={api} id={id} />
    </section>
  );
}

// ---------- connections ----------

function Connections({ api, o, intake, onChange }: { api: Api; o: Overview; intake: string; onChange: () => void }) {
  const [form, setForm] = useState({ name: "", environment: "", source: "" });
  const [made, setMade] = useState<{ name: string; key: string } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState("");
  const [asking, setAsking] = useState<{ id: string; what: "revoke" | "replace" } | null>(null);
  const [now] = useState(() => Date.now());
  async function act(work: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await work(); onChange(); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  const config = `exporters:\n  otlp_http/aegis:\n    endpoint: ${intake}\n    headers:\n      authorization: Bearer \${env:AEGIS_CONNECTION_KEY}\n    sending_queue:\n      batch: { flush_timeout: 2s, min_size: 500, max_size: 2000 }`;
  return (
    <div className="space-y-5">
      {error && <Status loading={false} error={error} />}
      {o.canManage ? <section className="panel p-6" aria-labelledby="new">
        <h2 id="new" className="font-display text-xl">New connection</h2>
        <p className={`mt-1 max-w-2xl text-sm ${muted}`}>One connection per environment. Its key decides where the data belongs, so these choices cannot be changed later.</p>
        <form className="mt-4 flex flex-wrap items-end gap-3 text-sm font-medium" onSubmit={(e) => { e.preventDefault(); setCopied(""); setMade(null); act(async () => { const r = await api.send("POST", "/api/telemetry/connections", form); setMade(r); setForm({ name: "", environment: "", source: "" }); }); }}>
          <label>Name<br /><input required minLength={2} maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={`${field} mt-1`} /></label>
          <label>Environment<br /><input required maxLength={40} placeholder="staging" value={form.environment} onChange={(e) => setForm({ ...form, environment: e.target.value })} className={`${field} mt-1 w-36`} /></label>
          <label>Kind of data<br /><select required value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })} className={`${field} mt-1`}><option value="" disabled>Choose</option>{Object.entries(o.classes).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
          <button type="submit" disabled={busy} className={`btn-primary ${small}`}>Create connection</button>
        </form>
        {made && <div className="mt-4 rounded-2xl bg-ui-well p-4 text-sm" role="status">
          <p><b>Key for {made.name}</b> (shown only now; treat it like a password):</p>
          <input readOnly aria-label="Connection key" value={made.key} onFocus={(e) => e.target.select()} className={`${field} font-mono-ui mt-2 w-full !text-xs`} />
          <div className="mt-3 flex items-center gap-3"><button type="button" className={`btn-ink ${small}`} onClick={() => copyText(made.key).then(() => setCopied("Copied."), () => setCopied("Could not copy. Select the key and copy it."))}>Copy key</button><span aria-live="polite">{copied}</span></div>
        </div>}
      </section> : <p className="panel px-4 py-3 text-sm">Owners and admins create and revoke connections and replace keys.</p>}
      <section className="panel p-6" aria-labelledby="list">
        <h2 id="list" className="font-display text-xl">Connections ({o.connections.length})</h2>
        {!o.connections.length && <p className={`mt-2 text-sm ${muted}`}>None yet.</p>}
        <ul className="mt-2 divide-y divide-ui-line text-sm">{o.connections.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
            <span className="min-w-0 break-words"><b>{c.name}</b> <SourceBadge s={c.source} /><br /><span className={`text-xs ${muted}`}>{c.environment} · key …{c.keyHint} · created {day(c.createdAt)} by {c.createdBy}{c.keyChangedAt > c.createdAt && ` · key replaced ${day(c.keyChangedAt)}`}</span>
              {c.status !== "revoked" && now - Date.parse(c.keyChangedAt) > 90 * 86400_000 && <span className="block text-xs font-semibold">This key is older than 90 days. Consider a new one.</span>}</span>
            {c.status === "revoked" ? <span className="badge">Revoked</span> : o.canManage && (asking?.id === c.id
              ? asking.what === "replace"
              ? <span className="flex flex-wrap items-center gap-2"><span className="text-xs">The old key stops at once.</span><button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => { setAsking(null); setCopied(""); setMade(null); act(async () => { setMade(await api.send("POST", `/api/telemetry/connections/${c.id}/key`)); }); }}>Yes, make a new key</button><button type="button" className={`btn-secondary ${small}`} onClick={() => setAsking(null)}>Cancel</button></span>
              : <span className="flex gap-2"><button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => { setAsking(null); act(async () => { await api.send("DELETE", `/api/telemetry/connections/${c.id}`); }); }}>Yes, revoke the key</button><button type="button" className={`btn-secondary ${small}`} onClick={() => setAsking(null)}>Cancel</button></span>
              : <span className="flex gap-2"><button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => setAsking({ id: c.id, what: "replace" })}>New key</button><button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => setAsking({ id: c.id, what: "revoke" })}>Revoke</button></span>)}
          </li>
        ))}</ul>
      </section>
      <section className="panel p-6" aria-labelledby="how">
        <h2 id="how" className="font-display text-xl">Connect an OpenTelemetry Collector</h2>
        <p className="mt-1 text-sm">As soon as data arrives, AEGIS watches these services by itself. See <a href="/monitoring" className="font-semibold underline">Monitoring</a>. Ready commands for every language: <a href="/start" className="font-semibold underline">Set-up</a>.</p>
        <p className={`mt-1 text-sm ${muted}`}>Add this exporter to your logs, metrics and traces pipelines, and give the Collector the key as the environment variable AEGIS_CONNECTION_KEY.</p>
        <pre className="telemetry-viewer mt-3 overflow-x-auto p-4 text-xs">{config}</pre>
      </section>
    </div>
  );
}
