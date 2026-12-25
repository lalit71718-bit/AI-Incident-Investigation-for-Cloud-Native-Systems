import type { Incident } from "./telemetry";

const ITEM_FIELDS = ["id", "kind", "service", "ts", "text", "value"] as const;

/** What the diagnosis engine may see: observations only. An allowlist, because ids name the fault (run-f01-...) and notes can describe it.
 * Same rule as backend/app/isolation.py. */
export function engineInput(i: Incident, id = "incident"): Incident {
  const telemetry = i.telemetry.map((t) => Object.fromEntries(ITEM_FIELDS.filter((k) => k in t).map((k) => [k, t[k]])) as Incident["telemetry"][number]);
  return { id, title: "", note: "", window: i.window, alerts: i.alerts, telemetry };
}
