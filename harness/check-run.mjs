// Usage: node harness/check-run.mjs [data/incidents/<file>.json ...]   (default: every collected incident)
// A quality check, NOT a score: does the collected telemetry show any sign of trouble on the true root-cause service?
// A run with no sign at all probably means the fault never fired (too little traffic, service not in this demo build),
// which is a reason to re-run it, not a reason to drop it. Weak runs are still reported as they are.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { here } from "./lib.mjs";

export function assess(inc) {
  const truth = inc.groundTruth?.rootCauseService;
  const norm = (x) => String(x).toLowerCase().replace(/[-_ ]/g, "");
  const mine = inc.telemetry.filter((t) => norm(t.service) === norm(truth));
  const signals = [];
  for (const t of mine) {
    if (t.kind === "span" && /\[error\]/.test(t.text)) signals.push(`error span: ${t.text}`);
    if (t.kind === "metric" && t.text === "error_rate_per_s" && t.value > 0) signals.push(`error rate ${t.value}/s`);
    if (t.kind === "metric" && t.text === "p95_latency_ms" && t.value > 1000) signals.push(`p95 ${t.value} ms`);
    if (t.kind === "log" && /error|fail|exception|timeout|refused|oom/i.test(t.text)) signals.push("error log line");
  }
  return { id: inc.id, fault: inc.groundTruth?.faultId, truth, items: inc.telemetry.length, itemsOnTruthService: mine.length, signals, verdict: signals.length ? "signal on the true service" : mine.length ? "WEAK: service present but no sign of trouble" : "WEAK: true service absent from the data" };
}

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
const dir = path.join(here, "..", "data", "incidents");
const files = !isMain ? [] : process.argv.length > 2 ? process.argv.slice(2) : fs.existsSync(dir) ? fs.readdirSync(dir).filter((f) => f.endsWith(".json")).map((f) => path.join(dir, f)) : [];

for (const f of files) {
  const r = assess(JSON.parse(fs.readFileSync(f, "utf8")));
  console.log(`${r.fault ?? "?"} ${r.id}: ${r.verdict} | ${r.itemsOnTruthService}/${r.items} items on ${r.truth}${r.signals.length ? " | " + [...new Set(r.signals)].slice(0, 3).join("; ") : ""}`);
}
