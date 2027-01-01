// Usage: node harness/workbench-test.mjs   Tests for intake parsing, decision gate and recovery check.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseTelemetryText, validateIntake, LIMITS } from "../lib/intake.ts";
import { gateState, checkConfirm, checkTransition } from "../lib/decisions.ts";
import { compareRecovery } from "../lib/recovery.ts";
import { filterItems, NO_FILTER } from "../lib/evidence.ts";
import { redact } from "../lib/telemetry.ts";

// intake
const p = parseTelemetryText("10:02:14 [log] Payment: ERROR timeout\n10:03 [metric] payment: p95_latency_ms = 2890\nnot a line\n[span] cart: GetCart = 38");
assert.equal(p.items.length, 3);
assert.equal(p.skipped, 1);
assert.deepEqual(p.items.map((i) => i.id), ["l1", "m1", "s1"]);
assert.equal(p.items[0].service, "payment");
assert.equal(p.items[1].value, 2890);
assert.equal(p.items[1].ts, "10:03:00");
assert.equal(p.items[2].ts, "00:00:00");
assert.equal(validateIntake({ title: "", alerts: ["a"] }).ok, false);
assert.equal(validateIntake({ title: "t", alerts: [] }).ok, false);
assert.equal(validateIntake({ title: "t", alerts: ["a"], telemetryText: "x\n".repeat(LIMITS.lines + 1) }).ok, false);
assert.equal(validateIntake({ title: "t", alerts: "a\nb" }).ok, true);

// gate
const e = (action) => ({ id: "x", at: "", incidentId: "i", actor: "t", detail: "", action });
assert.equal(gateState([]), "no-diagnosis");
assert.notEqual(checkTransition("no-diagnosis", "approve"), null);
assert.equal(checkTransition("confirmed", "approve"), null);
assert.equal(checkTransition("corrected", "block"), null);
assert.notEqual(checkTransition("rejected", "approve"), null);
assert.notEqual(checkTransition("approved", "block"), null);
assert.equal(gateState([e("confirm"), e("approve")]), "approved");
assert.equal(gateState([e("confirm"), e("approve"), e("investigation_run")]), "no-diagnosis");
assert.notEqual(checkConfirm([]), null); // nothing was investigated
assert.notEqual(checkConfirm([{ ...e("investigation_run"), detail: "Investigation run (offline rules); 0 hypotheses" }]), null); // no cause was named
assert.equal(checkConfirm([{ ...e("investigation_run"), detail: "Investigation run (offline rules); 10 hypotheses" }]), null);
assert.equal(gateState([e("acknowledge")]), "no-diagnosis"); // seeing a fault confirms no cause
assert.notEqual(checkTransition(gateState([e("acknowledge")]), "approve"), null);
assert.notEqual(checkTransition("confirmed", "recovery_check"), null);
assert.equal(checkTransition("approved", "recovery_check"), null);

// recovery
const it = (kind, service, text, value) => ({ id: "i", kind, service, ts: "00:00:00", text, value });
const before = [it("log", "pay", "ERROR slow"), it("log", "pay", "WARN slow"), it("span", "pay", "Charge", 2840)];
assert.equal(compareRecovery(before, [it("span", "pay", "Charge", 90)], "pay").verdict, "recovered");
assert.equal(compareRecovery(before, [it("log", "pay", "ERROR slow"), it("span", "pay", "Charge", 2700)], "pay").verdict, "not-recovered");
assert.equal(compareRecovery(before, [], "pay").verdict, "inconclusive");
assert.equal(compareRecovery([], [it("span", "pay", "Charge", 90)], "pay").verdict, "inconclusive");
// the same table runs against the Python version in backend/tests/test_recovery.py
const recoveryCases = JSON.parse(readFileSync(new URL("../backend/tests/recovery_cases.json", import.meta.url), "utf8")).cases;
assert.ok(recoveryCases.length >= 20);
const recoveryWindow = (w) => w === null ? [] : [
  ...Array.from({ length: w.errors }, () => it("log", "pay", "ERROR charge failed")),
  ...(w.ms === null ? [] : [it("metric", "pay", `p95_latency_ms${w.normal === undefined ? "" : ` (normal: ${w.normal})`}`, w.ms)]),
  it("log", "other", "ERROR unrelated"),
];
for (const c of recoveryCases) assert.equal(compareRecovery(recoveryWindow(c.before), recoveryWindow(c.after), "pay").verdict, c.verdict, c.name);
const fine = compareRecovery(recoveryWindow({ errors: 2, ms: 40 }), recoveryWindow({ errors: 0, ms: 45 }), "pay");
assert.equal(fine.reason, "No error logs any more, and latency was not a problem before the change and did not get worse.");
assert.equal(compareRecovery([it("log", "pay", "ERROR a"), { ...it("metric", "pay", "p95_latency_ms", 900), baseline: 40 }], [it("metric", "pay", "p95_latency_ms", 880)], "pay").verdict, "not-recovered");
// evidence filters
const view = [
  { id: "l1", kind: "log", service: "pay", ts: "0", text: "ERROR Timeout" },
  { id: "m1", kind: "metric", service: "cart", ts: "0", text: "cpu_percent", value: 10 },
];
const ids = (f, cited = new Set()) => filterItems(view, { ...NO_FILTER, ...f }, cited).map((i) => i.id);
assert.deepEqual(ids({}), ["l1", "m1"]);
assert.deepEqual(ids({ kind: "log" }), ["l1"]);
assert.deepEqual(ids({ service: "cart" }), ["m1"]);
assert.deepEqual(ids({ query: " timeout " }), ["l1"]);
assert.deepEqual(ids({ citedOnly: true }, new Set(["m1"])), ["m1"]);
assert.deepEqual(ids({ kind: "log", service: "cart" }), []);

// redaction (same rules as the backend). Secret-shaped values are built here so none is written in the file.
for (const s of ["AKIA" + "ABCDEFGH12345678", "AIza" + "x".repeat(35), "ghp_" + "a1".repeat(18), ["eyJ" + "a".repeat(12), "b".repeat(12), "c".repeat(12)].join(".")])
  assert.ok(!redact(`x ${s} y`).includes(s));
const dsn = redact("postgres://admin:s3cretpw@db:5432/app password=hunter22");
assert.ok(!dsn.includes("s3cretpw") && !dsn.includes("hunter22") && dsn.includes("postgres://[REDACTED]@db:5432/app"));
assert.equal(redact("tokens: 907 in"), "tokens: 907 in");
console.log("workbench tests passed");
