// Usage: node harness/telemetry-view-test.mjs   The small helpers behind the telemetry page.
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { ago, bar, evidenceSize, mb, ms, REASONS, short, toParams } from "../lib/telemetryView.ts";

const f = { range: "60", from: "", to: "", service: "a&b", environment: "", source: "live" };

test("filters become address parameters", () => {
  assert.equal(toParams(f, { errors: false, q: "50%" }), "minutes=60&service=a%26b&source=live&q=50%25");
  assert.equal(toParams({ ...f, range: "custom" }), null);
  const p = new URLSearchParams(toParams({ ...f, range: "custom", from: "2026-01-01T10:00", to: "2026-01-01T11:00" }));
  assert.equal(new Date(p.get("end")) - new Date(p.get("start")), 3600_000);
});

test("ages, numbers and durations", () => {
  const now = Date.parse("2026-01-02T00:00:00Z");
  assert.deepEqual([null, "2026-01-01T23:59:30Z", "2026-01-01T23:00:00Z", "2025-12-30T00:00:00Z", "2026-01-02T00:01:00Z"].map((x) => ago(x, now)), ["never", "30 s ago", "1 h ago", "3 d ago", "0 s ago"]);
  assert.deepEqual([null, 0, 0.12345, 42, 51234, 7.5e7, -2e9].map(short), ["–", "0", "0.123", "42", "51.2k", "75M", "-2G"]);
  assert.deepEqual([0, 500, 1.26e8].map(mb), ["0.0 MB", "less than 0.1 MB", "126.0 MB"]);
  assert.deepEqual([null, 2.34, 410.6, 2500].map(ms), ["unknown", "2.3 ms", "411 ms", "2.50 s"]);
});

test("span bars stay inside the trace", () => {
  const at = (n) => new Date(1000 + n).toISOString();
  assert.deepEqual(bar({ at: at(50), durationMs: 25 }, 1000, 100), { left: 50, width: 25 });
  for (const s of [{ at: at(100), durationMs: 90 }, { at: at(0), durationMs: null }]) { const b = bar(s, 1000, 100); assert.ok(b.left >= 0 && b.width >= 1 && b.left + b.width <= 100); }
  assert.deepEqual(bar({ at: at(0), durationMs: null }, 1000, 0), { left: 0, width: 100 });
});

test("every reason the backend can give has a readable text", () => {
  const src = ["otlp", "telemetry_routes", "telemetry_store"].map((n) => fs.readFileSync(new URL(`../backend/app/${n}.py`, import.meta.url), "utf8")).join("\n");
  const used = [...src.matchAll(/(?:Refused|TooLarge)\("(\w+)"|refuse\(\d+, "(\w+)"|note_failure\(c, kind, "(\w+)"|\(\("(\w+)", (?:r\[|got\[|f")|else "(value_invalid)"/g)].map((m) => m.slice(1).find(Boolean));
  assert.ok(used.length > 30);
  for (const r of ["storage_full", "too_many_series", "too_many_services", "request_expands_too_much", "server_busy"]) assert.ok(used.includes(r), r);
  assert.deepEqual([...new Set(used)].filter((r) => !REASONS[r]), []);
});

test("the size of saved evidence uses the same megabytes as its limits", () => {
  assert.deepEqual([0, 1, 1024, 96607, 20 * 1048576, 1048576 / 2].map(evidenceSize), ["0 KB", "1 KB", "1 KB", "95 KB", "20.0 MB", "0.5 MB"]);
});
