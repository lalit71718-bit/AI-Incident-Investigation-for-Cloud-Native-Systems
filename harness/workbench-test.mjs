// Usage: node harness/workbench-test.mjs   Tests for intake parsing, decision gate and recovery check.
import assert from "node:assert/strict";
import { parseTelemetryText, validateIntake, LIMITS } from "../lib/intake.ts";
import { gateState, checkTransition } from "../lib/decisions.ts";
import { compareRecovery } from "../lib/recovery.ts";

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
assert.notEqual(checkTransition("confirmed", "recovery_check"), null);
assert.equal(checkTransition("approved", "recovery_check"), null);

// recovery
const it = (kind, service, text, value) => ({ id: "i", kind, service, ts: "00:00:00", text, value });
const before = [it("log", "pay", "ERROR slow"), it("log", "pay", "WARN slow"), it("span", "pay", "Charge", 2840)];
assert.equal(compareRecovery(before, [it("span", "pay", "Charge", 90)], "pay").verdict, "recovered");
assert.equal(compareRecovery(before, [it("log", "pay", "ERROR slow"), it("span", "pay", "Charge", 2700)], "pay").verdict, "not-recovered");
assert.equal(compareRecovery(before, [], "pay").verdict, "inconclusive");
assert.equal(compareRecovery([], [it("span", "pay", "Charge", 90)], "pay").verdict, "inconclusive");
console.log("workbench tests passed");
