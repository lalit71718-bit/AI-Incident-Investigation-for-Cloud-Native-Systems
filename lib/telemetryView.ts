// Types and small pure helpers of the telemetry page.
export type Source = "live" | "synthetic" | "historical";
export type Rec = {
  id: number; kind: "log" | "metric" | "span"; service: string; environment: string; source: Source; at: string; receivedAt: string;
  traceId: string | null; spanId: string | null; attributes: Record<string, unknown>; issues: string[];
};
export type Log = Rec & { level: string; text: string };
export type Span = Rec & { parentSpanId: string | null; name: string; status: "unset" | "ok" | "error"; durationMs: number | null; depth: number; parentMissing: boolean };
export type Trace = { traceId: string; spans: Span[]; logs: Log[]; shortened: boolean };
export type TraceRow = { traceId: string; environment: string; source: Source; at: string; spans: number; errors: number; services: string[]; durationMs: number; name: string; service: string };
export type Metric = { name: string; type: string; unit: string; series: number; services: string[]; lastSeen: string };
export type Point = { at: string; value: number | null; p95?: number | null };
export type Series = { service: string; environment: string; source: Source; labels: Record<string, unknown>; type: string; unit: string; shownAs: string; readings: number; lastAt: string; points: Point[] };
export type Kind = { stored: number; duplicates: number; lastReceivedAt: string; lastEventAt: string | null };
export type Connection = { id: string; name: string; environment: string; source: Source; keyHint: string; createdBy: string; createdAt: string; keyChangedAt: string; status: "waiting" | "receiving" | "silent" | "revoked"; lastReceivedAt: string | null };
export type Overview = {
  connections: Connection[];
  services: { connectionId: string; service: string; up: boolean | null; kinds: Partial<Record<Rec["kind"], Kind>> }[];
  failures: { connectionId: string; kind: string; reason: string; count: number; lastAt: string; example: string }[];
  limits: { days: number; records: number; bytes: number; series: number };
  usage: { records: number; bytes: number };
  cleaning: { lastAt: string | null; failed: boolean };
  full: boolean; sharedFull: boolean; canManage: boolean; classes: Record<Source, string>;
};

export const REASONS: Record<string, string> = {
  environment_mismatch: "The data names another environment than its connection",
  organization_mismatch: "The data names another company",
  malformed_record: "The record has a broken structure",
  log_without_text: "Log without any text",
  span_without_valid_ids: "Span without a valid trace or span id",
  record_too_large: "Record larger than allowed",
  too_deep: "Record nested too deeply",
  metric_name_invalid: "Invalid metric name",
  metric_type_not_supported: "This metric type is not supported",
  no_recorded_value: "The sender reported that a metric stopped",
  value_missing: "Metric without a value", value_invalid: "Metric value is not a number", value_not_finite: "Metric value is not a finite number",
  histogram_invalid: "Histogram with inconsistent buckets",
  too_many_labels: "Metric with too many labels", label_too_long: "Metric label too long", labels_too_large: "Metric labels too large together",
  too_many_series: "Too many different label values", too_many_services: "Too many different service names",
  key_revoked: "Sent with a revoked key", too_many_requests: "Requests sent too fast", too_many_at_once: "Too many requests at the same time", request_too_slow: "Request arrived too slowly", server_busy: "The server was busy (the sender tries again)",
  request_malformed: "Request could not be read", request_too_large: "Request too large", too_many_records: "Too many records in one request",
  request_too_complex: "Too many small parts in one request", request_expands_too_much: "Records too large together, each counted with its resource",
  content_type_not_supported: "Wrong content type", content_encoding_not_supported: "Wrong compression",
  storage_full: "The storage of this company is full", storage_shared_full: "The storage that all companies share is full", storage_not_available: "The database did not answer (the sender tries again)", storage_refused: "The database refused the records",
};

export const RANGES: [string, string][] = [["15", "Last 15 minutes"], ["60", "Last hour"], ["360", "Last 6 hours"], ["1440", "Last 24 hours"], ["10080", "Last 7 days"], ["custom", "Choose times"]];
export type Filters = { range: string; from: string; to: string; service: string; environment: string; source: string };

/** Address parameters for the filters. Times are typed in local time and sent as UTC. Null while a chosen time is missing. */
export function toParams(f: Filters, extra: Record<string, string | boolean> = {}): string | null {
  const p = new URLSearchParams();
  if (f.range === "custom") {
    const [a, b] = [f.from, f.to].map((x) => new Date(x));
    if (isNaN(+a) || isNaN(+b)) return null;
    p.set("start", a.toISOString());
    p.set("end", b.toISOString());
  } else p.set("minutes", f.range);
  for (const [k, v] of Object.entries({ service: f.service, environment: f.environment, source: f.source, ...extra })) if (v) p.set(k, String(v));
  return p.toString();
}

export function ago(iso: string | null, now: number): string {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((now - Date.parse(iso)) / 1000));
  return s < 60 ? `${s} s ago` : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : `${Math.floor(s / 86400)} d ago`;
}

export function short(v: number | null | undefined): string {
  if (v === null || v === undefined) return "–";
  const a = Math.abs(v);
  if (a >= 1e9) return `${+(v / 1e9).toFixed(2)}G`;
  if (a >= 1e6) return `${+(v / 1e6).toFixed(2)}M`;
  if (a >= 1e4) return `${+(v / 1e3).toFixed(1)}k`;
  return String(+v.toPrecision(3));
}

export const mb = (v: number) => (v > 0 && v < 1e5 ? "less than 0.1 MB" : `${(v / 1e6).toFixed(1)} MB`);
/** Saved evidence of investigations. Its limits are powers of two (20 MB = 20 x 1024 x 1024 bytes), so the same is used to show them. */
export type EvidenceUse = { usedBytes: number; allowedBytes: number; usedPercent: number; snapshots: number; roomForRuns: number; serverFull: boolean; level: "ok" | "notice" | "strong-warning" | "full"; message: string | null };
export const evidenceSize = (v: number) => (v >= 1048576 / 10 ? `${(v / 1048576).toFixed(1)} MB` : `${Math.ceil(v / 1024)} KB`);
export const ms = (v: number | null) => (v === null ? "unknown" : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${v < 10 ? v.toFixed(1) : Math.round(v)} ms`);
export const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour12: false }) + "." + iso.slice(20, 23).padEnd(3, "0");
export const day = (iso: string) => new Date(iso).toLocaleString([], { hour12: false });

/** Position of a span inside its trace, in percent. */
export function bar(s: { at: string; durationMs: number | null }, start: number, total: number): { left: number; width: number } {
  const left = total > 0 ? Math.min(99, Math.max(0, ((Date.parse(s.at) - start) / total) * 100)) : 0;
  return { left, width: total > 0 ? Math.min(100 - left, Math.max(1, ((s.durationMs ?? 0) / total) * 100)) : 100 };
}
