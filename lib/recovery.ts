// Post-approval recovery check: compares telemetry before and after the (human-applied) change for one service.
import type { TelemetryItem } from "./telemetry";

export type RecoveryVerdict = "recovered" | "not-recovered" | "inconclusive";
export type RecoveryReport = {
  verdict: RecoveryVerdict;
  service: string;
  reason: string;
  before: { errorLogs: number; maxLatencyMs: number | null };
  after: { errorLogs: number; maxLatencyMs: number | null };
};

const isError = (i: TelemetryItem) => i.kind === "log" && /ERROR|WARN|OOM/i.test(i.text);
const isLatency = (i: TelemetryItem) => (i.kind === "span" || (i.kind === "metric" && /latency/i.test(i.text))) && typeof i.value === "number";

function stats(items: TelemetryItem[], service: string) {
  const mine = items.filter((i) => i.service === service);
  const lat = mine.filter(isLatency).map((i) => i.value as number);
  return { errorLogs: mine.filter(isError).length, maxLatencyMs: lat.length ? Math.max(...lat) : null };
}

export function compareRecovery(before: TelemetryItem[], after: TelemetryItem[], service: string): RecoveryReport {
  const b = stats(before, service);
  const a = stats(after, service);
  const base = { service, before: b, after: a };
  if (after.filter((i) => i.service === service).length === 0)
    return { ...base, verdict: "inconclusive", reason: `No post-change telemetry for ${service}; nothing to compare.` };
  if (b.errorLogs === 0 && b.maxLatencyMs === null)
    return { ...base, verdict: "inconclusive", reason: "The earlier window had no error or latency signal for this service." };
  const errGone = a.errorLogs < b.errorLogs || b.errorLogs === 0;
  const latDrop = b.maxLatencyMs === null || a.maxLatencyMs === null || a.maxLatencyMs <= b.maxLatencyMs * 0.5;
  if (a.errorLogs === 0 && latDrop) return { ...base, verdict: "recovered", reason: "No error logs and latency at most half of the earlier peak." };
  if (errGone && latDrop && a.errorLogs <= b.errorLogs / 2) return { ...base, verdict: "recovered", reason: "Error logs at least halved and latency at most half of the earlier peak." };
  return { ...base, verdict: "not-recovered", reason: "Error logs or latency did not drop enough compared with the earlier window." };
}
