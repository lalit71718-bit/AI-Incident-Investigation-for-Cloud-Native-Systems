// Usage: node harness/collect.mjs F04 [--minutes 5]
// Pulls a bounded window of metrics (Prometheus), traces (Jaeger) and logs (docker compose logs)
// and writes data/incidents/<runId>.json in the shape the workbench reads.
// Env: PROM_URL (http://localhost:9090), JAEGER_URL (http://localhost:8080/jaeger/ui), DEMO_DIR.
import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { getFault, here, arg, demoDir } from "./lib.mjs";

const PROM = process.env.PROM_URL || "http://localhost:9090";
const JAEGER = process.env.JAEGER_URL || "http://localhost:8080/jaeger/ui";
const PER_SERVICE_LOGS = 8;

const hhmmss = (d) => d.toISOString().slice(11, 19);

// ---- Pure transform: raw collector output -> incident. Tested without Docker (see harness/selftest.mjs). ----
export function buildIncident({ fault, start, end, p95, errRate, spans, logs, flagChangeAt }) {
  const items = [];
  let m = 0, l = 0, s = 0;
  const ts0 = hhmmss(end);

  for (const r of p95) items.push({ id: `m${++m}`, kind: "metric", service: r.service, ts: ts0, text: "p95_latency_ms", value: Math.round(r.value) });
  for (const r of errRate) items.push({ id: `m${++m}`, kind: "metric", service: r.service, ts: ts0, text: "error_rate_per_s", value: Number(r.value.toFixed(3)) });

  const bySvc = new Map();
  for (const sp of spans) {
    if (!bySvc.has(sp.service)) bySvc.set(sp.service, []);
    bySvc.get(sp.service).push(sp);
  }
  for (const [svc, list] of bySvc) {
    const top = [...list].sort((a, b) => Number(b.error) - Number(a.error) || b.ms - a.ms).slice(0, 3);
    for (const sp of top) {
      items.push({ id: `s${++s}`, kind: "span", service: svc, ts: hhmmss(sp.at), text: `${sp.op}${sp.error ? " [error]" : ""}`, value: Math.round(sp.ms) });
    }
  }
  for (const lg of logs) items.push({ id: `l${++l}`, kind: "log", service: lg.service, ts: hhmmss(lg.at ?? end), text: lg.text.slice(0, 240) });

  // Neutral change event: says that configuration changed, not which fault it was.
  if (flagChangeAt) items.push({ id: "e1", kind: "event", service: "flagd", ts: hhmmss(flagChangeAt), text: "Feature flag configuration changed" });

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
    telemetry: items.slice(0, 90),
    // Ground truth is for scoring only; the API strips it before anything reaches the analyzer or the browser.
    groundTruth: { faultId: fault.id, type: fault.type, rootCauseService: fault.rootCauseService },
  };
}

// ---- Collectors ----
async function getJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} -> HTTP ${res.status}`);
  return res.json();
}

async function promVector(query) {
  const d = await getJson(`${PROM}/api/v1/query?query=${encodeURIComponent(query)}`);
  return (d.data?.result ?? [])
    .map((r) => ({ service: r.metric.service_name || r.metric.service || "unknown", value: Number(r.value[1]) }))
    .filter((r) => Number.isFinite(r.value));
}

async function jaegerSpans(minutes) {
  const services = (await getJson(`${JAEGER}/api/services`)).data ?? [];
  const out = [];
  for (const svc of services) {
    if (svc.startsWith("jaeger")) continue;
    const d = await getJson(`${JAEGER}/api/traces?service=${encodeURIComponent(svc)}&lookback=${minutes}m&limit=30`);
    for (const t of d.data ?? []) {
      for (const sp of t.spans) {
        const service = t.processes?.[sp.processID]?.serviceName ?? svc;
        if (service !== svc) continue;
        out.push({
          service,
          op: sp.operationName,
          ms: sp.duration / 1000,
          at: new Date(sp.startTime / 1000),
          error: (sp.tags ?? []).some((x) => x.key === "error" && x.value === true),
        });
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
    if (c >= PER_SERVICE_LOGS) continue;
    counts.set(service, c + 1);
    out.push({ service, text: m[2].trim() });
  }
  return out;
}

async function main() {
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

  const incident = buildIncident({ fault, start, end, p95, errRate, spans, logs, flagChangeAt: changeAt });
  const dir = path.join(here, "..", "data", "incidents");
  fs.mkdirSync(dir, { recursive: true });
  const file = path.join(dir, `${incident.id}.json`);
  fs.writeFileSync(file, JSON.stringify(incident, null, 2));
  console.log(`Wrote ${file} (${incident.telemetry.length} telemetry items)`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main().catch((e) => {
    console.error(e.message);
    process.exit(1);
  });
}
