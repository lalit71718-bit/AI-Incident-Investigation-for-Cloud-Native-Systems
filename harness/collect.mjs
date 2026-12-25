// Usage: node harness/collect.mjs F04 [--minutes 5]
// Pulls a bounded window of metrics (Prometheus), traces (Jaeger) and logs (docker compose logs)
// and writes data/incidents/<runId>.json in the shape the workbench reads.
// Env: PROM_URL (http://localhost:9090), JAEGER_URL (http://localhost:8080/jaeger/ui), DEMO_DIR.
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { catalog, getFault, here, arg, demoDir, assertLocalTarget, provenance } from "./lib.mjs";

const PROM = process.env.PROM_URL || "http://localhost:9090";
const JAEGER = process.env.JAEGER_URL || "http://localhost:8080/jaeger/ui";
const PER_SERVICE_LOGS = 8;
const PER_SERVICE_SPANS = 4;
export const MAX_ITEMS = 160;

// Failing to export telemetry is a monitoring problem, not a symptom of the incident: such lines are kept only if there is room.
const EXPORT_NOISE = /otel-collector|export(?:er)? .*time(?:d )?out|exporter timed out|failed to (?:export|upload)|(?:traces|logs|metrics) export|HttpExporter|PeriodicMetricReader/i;

// Some demo services say in their error text that a feature flag caused the failure. That would hand the answer to the
// analyzer, so such a message is withheld; the fact that an error happened is kept.
const FLAG_NAMES = catalog.map((f) => f.flag.toLowerCase());
const namesTheFault = (text) => /feature.?flag|flag enabled/i.test(text) || FLAG_NAMES.some((f) => text.toLowerCase().includes(f));

const kebab = (s) => s.replace(/([a-z0-9])([A-Z])/g, "$1-$2").toLowerCase();

// Who called whom, from trace parent links. `all` holds every span of every fetched trace.
// A failed client call that never reached the other side has no child span, so its target is read from the call's own attributes.
export function buildDependencies(all) {
  const byId = new Map(all.filter((x) => x.spanId).map((x) => [x.spanId, x]));
  const answered = new Set();
  const edges = new Map();
  const add = (from, to, ms, error) => {
    if (!from || !to || from === to) return;
    const k = `${from}>${to}`;
    const e = edges.get(k) ?? { from, to, calls: 0, errors: 0, maxMs: 0 };
    e.calls++;
    if (error) e.errors++;
    e.maxMs = Math.max(e.maxMs, Math.round(ms));
    edges.set(k, e);
  };
  for (const sp of byId.values()) {
    const parent = sp.parentId && byId.get(sp.parentId);
    if (!parent) continue;
    if (parent.service !== sp.service) {
      answered.add(parent.spanId);
      add(parent.service, sp.service, Math.max(sp.ms, parent.client ? parent.ms : 0), sp.error || (parent.client && parent.error));
    }
  }
  for (const sp of byId.values()) {
    if (!sp.client || !sp.error || answered.has(sp.spanId) || !sp.target) continue;
    add(sp.service, sp.target, sp.ms, true);
  }
  return [...edges.values()].sort((a, b) => b.errors - a.errors || b.calls - a.calls);
}

// "oteldemo.PaymentService" -> "payment"; otherwise the peer name the caller recorded.
export function callTarget(attrs) {
  const rpc = attrs["rpc.service"]?.match(/(?:^|\.)(\w+?)Service$/);
  return rpc ? kebab(rpc[1]) : attrs["peer.service"] || null;
}

// Application errors before export noise, near-identical lines once, at most PER_SERVICE_LOGS each, services taken in turn.
export function pickLogs(logs, room) {
  const bySvc = new Map();
  const seen = new Set();
  for (const lg of logs) {
    const key = `${lg.service}|${lg.text.replace(/[0-9a-f]{12,}|\d+/gi, "#")}`;
    if (seen.has(key)) continue;
    seen.add(key);
    if (!bySvc.has(lg.service)) bySvc.set(lg.service, []);
    bySvc.get(lg.service).push(lg);
  }
  const queues = [...bySvc.values()].map((q) => [...q.filter((x) => !EXPORT_NOISE.test(x.text)), ...q.filter((x) => EXPORT_NOISE.test(x.text))].slice(0, PER_SERVICE_LOGS));
  const app = [], noise = [];
  for (let n = 0; n < PER_SERVICE_LOGS; n++) for (const q of queues) if (q[n]) (EXPORT_NOISE.test(q[n].text) ? noise : app).push(q[n]);
  return [...app, ...noise].slice(0, Math.max(0, room));
}

const hhmmss = (d) => d.toISOString().slice(11, 19);

// ---- Pure transform: raw collector output -> incident. Tested without Docker (see harness/selftest.mjs). ----
export function buildIncident({ fault, start, end, p95, errRate, spans, logs, flagChangeAt, control, dependencies = [] }) {
  const items = [];
  // Neutral change event: says that configuration changed, not which fault it was. Added first so that the size limit can never drop it.
  if (flagChangeAt) items.push({ id: "e1", kind: "event", service: "flagd", ts: hhmmss(flagChangeAt), text: "Feature flag configuration changed" });
  let m = 0, l = 0, s = 0;
  const ts0 = hhmmss(end);

  // Optional no-fault control window: what each service normally shows. It is added to the item (numeric `baseline`) and to its
  // text, so every analyzer, including the raw-log baseline, sees the same information.
  const norm = (map, svc) => (map && map.has(svc) ? map.get(svc) : null);
  for (const r of p95) {
    const b = norm(control?.p95, r.service);
    const it = { id: `m${++m}`, kind: "metric", service: r.service, ts: ts0, text: "p95_latency_ms", value: Math.round(r.value) };
    if (b !== null) { it.baseline = Math.round(b); it.text += ` (normal: ${it.baseline})`; }
    items.push(it);
  }
  for (const r of errRate) {
    const b = norm(control?.errRate, r.service);
    const it = { id: `m${++m}`, kind: "metric", service: r.service, ts: ts0, text: "error_rate_per_s", value: Number(r.value.toFixed(3)) };
    if (b !== null) { it.baseline = Number(b.toFixed(3)); it.text += ` (normal: ${it.baseline})`; }
    items.push(it);
  }

  const bySvc = new Map();
  for (const sp of spans) {
    if (!bySvc.has(sp.service)) bySvc.set(sp.service, []);
    bySvc.get(sp.service).push(sp);
  }
  for (const [svc, list] of bySvc) {
    // The worst span of each operation, failed ones first: three copies of the same call would hide the call that explains it.
    const worst = new Map();
    for (const sp of [...list].sort((a, b) => Number(b.error) - Number(a.error) || b.ms - a.ms)) {
      if (!worst.has(sp.op)) worst.set(sp.op, sp);
    }
    for (const sp of [...worst.values()].slice(0, PER_SERVICE_SPANS)) {
      const why = sp.error && sp.message && !namesTheFault(sp.message) ? ` ${sp.message.slice(0, 160)}` : "";
      items.push({ id: `s${++s}`, kind: "span", service: svc, ts: hhmmss(sp.at), text: `${sp.op}${sp.error ? ` [error]${why}` : ""}`, value: Math.round(sp.ms) });
    }
  }
  const kept = pickLogs(logs.map((lg) => (namesTheFault(lg.text) ? { ...lg, text: "ERROR (message withheld by the collector)" } : lg)), MAX_ITEMS - items.length);
  for (const lg of kept) items.push({ id: `l${++l}`, kind: "log", service: lg.service, ts: hhmmss(lg.at ?? end), text: lg.text.slice(0, 240) });

  const alerts = [];
  for (const r of p95) if (r.value > 1000) alerts.push(`${r.service} p95 latency > ${Math.round(r.value)}ms`);
  for (const r of errRate) if (r.value > 0) alerts.push(`${r.service} error rate > 0`);

  const runId = `run-${fault.id.toLowerCase()}-${end.toISOString().replace(/[-:T]/g, "").slice(0, 14)}`;
  return {
    id: runId,
    title: `Collected run ${runId.slice(-10)}`,
    window: `${hhmmss(start)} - ${hhmmss(end)}`,
    alerts: alerts.length ? alerts.slice(0, 6) : ["no threshold alert fired (collector found no anomaly)"],
    note: "Collected from the OpenTelemetry Demo.",
    source: "collected",
    telemetry: items.slice(0, MAX_ITEMS),
    dependencies,
    // Ground truth is for scoring only; the API strips it before anything reaches the analyzer or the browser.
    groundTruth: { faultId: fault.id, type: fault.type, rootCauseService: fault.rootCauseService },
  };
}

// ---- Collectors ----
// Gaps in collected data (a service whose traces could not be fetched) are recorded here and written into the incident note.
const gaps = [];

// The demo can be slow or briefly unreachable on a small machine; retry network-level failures (not HTTP errors).
async function fetchRetry(url, attempts = 4) {
  for (let i = 1; ; i++) {
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(120000) });
      if ([502, 503, 504].includes(res.status) && i < attempts) throw new Error(`HTTP ${res.status}`);
      return res;
    } catch (e) {
      if (i >= attempts) throw new Error(`${url} -> ${e.cause?.code ?? e.name}: ${e.message} (after ${i} attempts)`);
      await new Promise((r) => setTimeout(r, 5000 * i));
    }
  }
}

async function getJson(url) {
  const res = await fetchRetry(url);
  if (!res.ok) throw new Error(`${url} -> HTTP ${res.status}`);
  return res.json();
}

async function promVector(query, atIso) {
  const d = await getJson(`${PROM}/api/v1/query?query=${encodeURIComponent(query)}${atIso ? `&time=${encodeURIComponent(atIso)}` : ""}`);
  return (d.data?.result ?? [])
    .map((r) => ({ service: r.metric.service_name || r.metric.service || "unknown", value: Number(r.value[1]) }))
    .filter((r) => Number.isFinite(r.value));
}

// Jaeger 2.x removed the v1 query API (/api/services, /api/traces); it serves OTLP-JSON under /api/v3.
// v3 is tried first; the v1 shape is kept as a fallback for older Jaeger versions.
const allSpans = []; // every span of every fetched trace, for the service map

async function jaegerSpansV3(minutes) {
  const services = (await getJson(`${JAEGER}/api/v3/services`)).services ?? [];
  const end = new Date();
  const start = new Date(end.getTime() - minutes * 60000);
  const out = [];
  for (const svc of services) {
    if (svc.startsWith("jaeger")) continue;
    const url =
      `${JAEGER}/api/v3/traces?query.service_name=${encodeURIComponent(svc)}` +
      `&query.start_time_min=${start.toISOString()}&query.start_time_max=${end.toISOString()}&query.search_depth=30`;
    let res;
    try {
      res = await fetchRetry(url);
    } catch (e) {
      gaps.push(`traces for ${svc} could not be fetched (${String(e.message).slice(0, 80)})`);
      continue;
    }
    if (res.status === 404) continue; // "No traces found" for this service in the window
    if (!res.ok) {
      gaps.push(`traces for ${svc} could not be fetched (HTTP ${res.status})`);
      continue;
    }
    for (const line of (await res.text()).split("\n")) {
      if (!line.trim()) continue;
      for (const rs of JSON.parse(line).result?.resourceSpans ?? []) {
        const service = rs.resource?.attributes?.find((a) => a.key === "service.name")?.value?.stringValue;
        for (const ss of rs.scopeSpans ?? []) {
          for (const sp of ss.spans ?? []) {
            const t0 = BigInt(sp.startTimeUnixNano);
            const attrs = Object.fromEntries((sp.attributes ?? []).map((a) => [a.key, a.value?.stringValue]));
            const span = {
              service,
              op: sp.name,
              ms: Number(BigInt(sp.endTimeUnixNano) - t0) / 1e6,
              at: new Date(Number(t0 / 1000000n)),
              error: sp.status?.code === 2 || sp.status?.code === "STATUS_CODE_ERROR",
              message: (sp.status?.message ?? "").replace(/\s+/g, " ").trim(),
              spanId: sp.spanId,
              parentId: sp.parentSpanId,
              client: sp.kind === 3 || sp.kind === "SPAN_KIND_CLIENT",
              target: callTarget(attrs),
            };
            if (service) allSpans.push(span);
            if (service === svc) out.push(span);
          }
        }
      }
    }
  }
  return out;
}

async function jaegerSpans(minutes) {
  try {
    return await jaegerSpansV3(minutes);
  } catch (e) {
    if (!/HTTP 404/.test(String(e))) throw e;
  }
  const services = (await getJson(`${JAEGER}/api/services`)).data ?? [];
  const out = [];
  for (const svc of services) {
    if (svc.startsWith("jaeger")) continue;
    const d = await getJson(`${JAEGER}/api/traces?service=${encodeURIComponent(svc)}&lookback=${minutes}m&limit=30`);
    for (const t of d.data ?? []) {
      for (const sp of t.spans) {
        const service = t.processes?.[sp.processID]?.serviceName ?? svc;
        const tag = (k) => (sp.tags ?? []).find((x) => x.key === k)?.value;
        const span = {
          service,
          op: sp.operationName,
          ms: sp.duration / 1000,
          at: new Date(sp.startTime / 1000),
          error: tag("error") === true,
          message: String(tag("otel.status_description") ?? "").replace(/\s+/g, " ").trim(),
          spanId: sp.spanID,
          parentId: sp.references?.find((r) => r.refType === "CHILD_OF")?.spanID,
          client: tag("span.kind") === "client",
          target: callTarget({ "rpc.service": tag("rpc.service"), "peer.service": tag("peer.service") }),
        };
        allSpans.push(span);
        if (service === svc) out.push(span);
      }
    }
  }
  return out;
}

function dockerLogs(minutes) {
  const raw = execFileSync("docker", ["compose", "logs", "--no-color", "--since", `${minutes}m`], {
    cwd: demoDir(),
    encoding: "utf8",
    maxBuffer: 64 * 1024 * 1024,
  });
  const counts = new Map();
  const out = [];
  for (const line of raw.split("\n")) {
    const m = line.match(/^([\w.-]+?)(?:-\d+)?\s+\|\s+(.*)$/);
    if (!m || !/error|warn|exception|timeout|fail|oom|refused/i.test(m[2])) continue;
    const service = m[1].replace(/^.*?-/, (s) => s).replace(/^opentelemetry-demo-/, "");
    const c = counts.get(service) ?? 0;
    if (c >= 500) continue; // pickLogs chooses the useful ones
    counts.set(service, c + 1);
    out.push({ service, text: m[2].trim() });
  }
  return out;
}

async function main() {
  assertLocalTarget(PROM, JAEGER);
  const fault = getFault(process.argv[2]);
  const minutes = Number(arg("minutes", "5"));
  const end = new Date();
  const start = new Date(end.getTime() - minutes * 60000);
  const changeAt = arg("changed-at") ? new Date(arg("changed-at")) : null;

  const p95 = await promVector(
    `histogram_quantile(0.95, sum by (le, service_name) (rate(traces_span_metrics_duration_milliseconds_bucket[${minutes}m])))`,
  );
  const errRate = await promVector(
    `sum by (service_name) (rate(traces_span_metrics_calls_total{status_code="STATUS_CODE_ERROR"}[${minutes}m]))`,
  );
  const spans = await jaegerSpans(minutes);
  const logs = dockerLogs(minutes);

  // No-fault control: the same two metrics, evaluated at the end of the quiet period before injection.
  let control = null;
  const controlAt = arg("control-at", null);
  if (controlAt) {
    const cm = Number(arg("control-minutes", "2"));
    const toMap = (v) => new Map(v.filter((r) => r.service !== "unknown").map((r) => [r.service, r.value]));
    control = {
      p95: toMap(await promVector(`histogram_quantile(0.95, sum by (le, service_name) (rate(traces_span_metrics_duration_milliseconds_bucket[${cm}m])))`, controlAt)),
      errRate: toMap(await promVector(`sum by (service_name) (rate(traces_span_metrics_calls_total{status_code="STATUS_CODE_ERROR"}[${cm}m]))`, controlAt)),
    };
  }

  const incident = buildIncident({ fault, start, end, p95, errRate, spans, logs, flagChangeAt: changeAt, control, dependencies: buildDependencies(allSpans) });
  if (control) incident.note = `${incident.note ?? ""} Metrics carry a no-fault control value ("normal") measured ${controlAt}.`.trim();
  incident.provenance = provenance();
  if (gaps.length) {
    console.warn(`WARNING: incomplete data: ${gaps.join("; ")}`);
    incident.note = `${incident.note ?? ""} Data gaps: ${gaps.join("; ")}.`.trim();
  }
  const dir = path.join(here, "..", "data", "incidents");
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${incident.id}.json`);
  fs.writeFileSync(file, JSON.stringify(incident, null, 2));
  console.log(`Wrote ${file} (${incident.telemetry.length} telemetry items, ${incident.dependencies.length} service calls)`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((e) => {
    console.error(e.message);
    process.exit(1);
  });
}
