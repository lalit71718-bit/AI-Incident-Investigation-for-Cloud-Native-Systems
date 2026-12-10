// Usage: node harness/reset.mjs   Turns every fault flag back to "off".
import { readFlags, writeFlags } from "./lib.mjs";

const { file, json } = readFlags();
let n = 0;
for (const f of Object.values(json.flags ?? {})) {
  if (f.variants && "off" in f.variants && f.defaultVariant !== "off") {
    f.defaultVariant = "off";
    n++;
  }
}
writeFlags(file, json);
console.log(`Reset ${n} flag(s) to off.`);
