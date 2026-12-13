// Usage: node harness/selftest.mjs   Checks catalog shape and the collector transform without Docker.
import assert from "node:assert/strict";
import { catalog, assertLocalTarget } from "./lib.mjs";
import { assess } from "./check-run.mjs";
import { buildIncident } from "./collect.mjs";

assert.equal(catalog.length, 12, "12 faults");
assert.equal(new Set(catalog.map((f) => f.type)).size, 4, "4 fault types");
assert.equal(new Set(catalog.map((f) => f.id)).size, 12, "unique ids");
for (const f of catalog) assert.ok(f.flag && f.variant && f.rootCauseService, `${f.id} complete`);

const end = new Date("2026-12-12T10:07:00Z");
const inc = buildIncident({
  fault: catalog[3],
  start: new Date(end.getTime() - 300000),
  end,
  p95: [{ service: "checkout", value: 3100 }, { service: "cart", value: 40 }],
  errRate: [{ service: "payment", value: 0.8 }],
  spans: [{ service: "payment", op: "charge", ms: 2800, at: end, error: true }],
  logs: [{ service: "payment", text: "ERROR charge failed" }],
  flagChangeAt: new Date(end.getTime() - 240000),
});
assert.ok(inc.alerts.some((a) => a.startsWith("checkout")), "latency alert");
assert.ok(inc.telemetry.every((t) => t.id && t.kind && t.service));
assert.equal(new Set(inc.telemetry.map((t) => t.id)).size, inc.telemetry.length, "ids unique");
assert.equal(inc.groundTruth.rootCauseService, "payment");
assert.ok(!JSON.stringify(inc.telemetry).includes("paymentFailure"), "no fault name leaks into telemetry");

// Safety guard: only local targets, unless explicitly overridden.
assertLocalTarget("http://localhost:9090", "http://127.0.0.1:8080/jaeger/ui", "http://[::1]:9090");
assert.throws(() => assertLocalTarget("https://prod.example.com"), /Refusing to collect/);
assert.throws(() => assertLocalTarget("http://10.0.0.5:9090"), /Refusing to collect/);

// Run-quality check: signal on the true service vs. weak data.
const mk = (telemetry) => ({ id: "t", groundTruth: { faultId: "F04", rootCauseService: "payment" }, telemetry });
assert.match(assess(mk([{ kind: "span", service: "payment", text: "charge [error]", value: 5 }])).verdict, /signal/);
assert.match(assess(mk([{ kind: "metric", service: "cart", text: "p95_latency_ms", value: 9000 }])).verdict, /absent/);
assert.match(assess(mk([{ kind: "metric", service: "payment", text: "p95_latency_ms", value: 12 }])).verdict, /WEAK: service present/);

// No-fault control: normal values attach to metric items and to their text.
{
  const incC = buildIncident({
    fault: catalog[0], start: new Date("2026-12-12T10:00:00Z"), end: new Date("2026-12-12T10:07:00Z"),
    p95: [{ service: "ad", value: 3400 }, { service: "cart", value: 20 }], errRate: [{ service: "ad", value: 0.5 }],
    spans: [], logs: [], flagChangeAt: null,
    control: { p95: new Map([["ad", 150]]), errRate: new Map([["ad", 0]]) },
  });
  const ad = incC.telemetry.find((t) => t.service === "ad" && t.text.startsWith("p95"));
  assert.equal(ad.baseline, 150); assert.match(ad.text, /normal: 150/);
  const cart = incC.telemetry.find((t) => t.service === "cart");
  assert.equal(cart.baseline, undefined); assert.equal(cart.text, "p95_latency_ms"); // no control value: left untouched
}

console.log("selftest ok");
