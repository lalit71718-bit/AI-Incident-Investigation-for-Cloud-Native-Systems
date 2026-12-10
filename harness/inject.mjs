// Usage: node harness/inject.mjs F04   (DEMO_DIR must point at an opentelemetry-demo checkout)
// Sets one fault flag. Resets every other fault flag first so exactly one fault is active.
import { getFault, readFlags, writeFlags } from "./lib.mjs";

const fault = getFault(process.argv[2]);
const { file, json } = readFlags();
const flags = json.flags ?? {};
const entry = flags[fault.flag];
if (!entry) throw new Error(`Flag "${fault.flag}" is not in ${file}. Update harness/faults.json for your demo version.`);
if (!entry.variants || !(fault.variant in entry.variants))
  throw new Error(`Variant "${fault.variant}" not defined for ${fault.flag}. Available: ${Object.keys(entry.variants ?? {}).join(", ")}`);

for (const [name, f] of Object.entries(flags)) {
  if (f.variants && "off" in f.variants) f.defaultVariant = "off";
  if (name === fault.flag) f.defaultVariant = fault.variant;
}
writeFlags(file, json);
console.log(`Injected ${fault.id} (${fault.type}); flagd reloads the file automatically.`);
console.log(`Started at ${new Date().toISOString()}`);
