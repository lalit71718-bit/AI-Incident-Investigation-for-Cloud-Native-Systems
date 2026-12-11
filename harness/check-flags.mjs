// Usage: $env:DEMO_DIR="C:\path\to\opentelemetry-demo"; npm run harness:check-flags
// Checks that every fault's flag AND variant exists in the demo's flagd file. Exits 1 if any is missing.
import { catalog, readFlags } from "./lib.mjs";

const { file, json } = readFlags();
const flags = json.flags ?? {};
let bad = 0;
for (const f of catalog) {
  const e = flags[f.flag];
  const ok = e && e.variants && f.variant in e.variants;
  if (!ok) bad++;
  console.log(`${f.id} ${f.flag}=${f.variant}: ${ok ? "ok" : e ? `VARIANT MISSING (has: ${Object.keys(e.variants ?? {}).join(", ")})` : "FLAG MISSING"}`);
}
console.log(bad ? `\n${bad} problem(s) in ${file}` : `\nall ${catalog.length} faults match ${file}`);
process.exit(bad ? 1 : 0);
