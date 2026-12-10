// Free-form alert intake: pure parsing and bounds, no I/O (unit-tested with plain Node).
import type { TelemetryItem, TelemetryKind } from "./telemetry";

export const LIMITS = { title: 120, alerts: 10, alertLen: 200, lines: 200, lineLen: 500 };

export type IntakeInput = { title?: unknown; alerts?: unknown; telemetryText?: unknown; window?: unknown };
export type IntakeResult =
  | { ok: true; title: string; window: string; alerts: string[]; telemetry: TelemetryItem[]; skipped: number }
  | { ok: false; error: string };

const LINE = /^(?:(\d{1,2}:\d{2}(?::\d{2})?)\s+)?\[(log|metric|span|event)\]\s+([A-Za-z0-9._-]+):\s*(.+)$/i;
const VALUE = /^(.*?)\s*=\s*(-?\d+(?:\.\d+)?)\s*$/;
const PREFIX: Record<TelemetryKind, string> = { log: "l", metric: "m", span: "s", event: "e" };

// Line format: `[HH:MM[:SS] ]\[kind] service: text [= number]`, e.g. `10:02:14 [log] payment: ERROR timeout`.
export function parseTelemetryText(text: string): { items: TelemetryItem[]; skipped: number } {
  const counts: Record<string, number> = {};
  const items: TelemetryItem[] = [];
  let skipped = 0;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const m = LINE.exec(line);
    if (!m) {
      skipped++;
      continue;
    }
    const kind = m[2].toLowerCase() as TelemetryKind;
    let body = m[4].trim();
    let value: number | undefined;
    const v = VALUE.exec(body);
    if (v) {
      body = v[1].trim();
      value = Number(v[2]);
    }
    counts[kind] = (counts[kind] ?? 0) + 1;
    const ts = m[1] ? (m[1].length <= 5 ? `${m[1]}:00` : m[1]) : "00:00:00";
    items.push({ id: `${PREFIX[kind]}${counts[kind]}`, kind, service: m[3].toLowerCase(), ts, text: body, ...(value !== undefined ? { value } : {}) });
  }
  return { items, skipped };
}

export function validateIntake(input: IntakeInput): IntakeResult {
  const title = typeof input.title === "string" ? input.title.trim() : "";
  if (!title) return { ok: false, error: "A title is required." };
  if (title.length > LIMITS.title) return { ok: false, error: `Title must be at most ${LIMITS.title} characters.` };
  const alertsIn = Array.isArray(input.alerts)
    ? input.alerts
    : typeof input.alerts === "string"
      ? input.alerts.split(/\r?\n/)
      : [];
  const alerts = alertsIn.filter((a): a is string => typeof a === "string").map((a) => a.trim()).filter(Boolean);
  if (alerts.length === 0) return { ok: false, error: "At least one alert line is required." };
  if (alerts.length > LIMITS.alerts) return { ok: false, error: `At most ${LIMITS.alerts} alerts.` };
  if (alerts.some((a) => a.length > LIMITS.alertLen)) return { ok: false, error: `Each alert must be at most ${LIMITS.alertLen} characters.` };
  const text = typeof input.telemetryText === "string" ? input.telemetryText : "";
  const lines = text.split(/\r?\n/).filter((l) => l.trim());
  if (lines.length > LIMITS.lines) return { ok: false, error: `At most ${LIMITS.lines} telemetry lines.` };
  if (lines.some((l) => l.length > LIMITS.lineLen)) return { ok: false, error: `Each telemetry line must be at most ${LIMITS.lineLen} characters.` };
  const { items, skipped } = parseTelemetryText(text);
  const window = typeof input.window === "string" && input.window.trim() ? input.window.trim().slice(0, 60) : "user-supplied window";
  return { ok: true, title, window, alerts, telemetry: items, skipped };
}
