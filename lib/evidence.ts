// Pure filtering for the telemetry viewer (unit-tested with plain Node).
export type ViewItem = { id: string; kind: string; service: string; ts: string; text: string; value?: number };
export type EvidenceFilter = { kind: string; service: string; query: string; citedOnly: boolean };

export const NO_FILTER: EvidenceFilter = { kind: "", service: "", query: "", citedOnly: false };

export function filterItems<T extends ViewItem>(items: T[], f: EvidenceFilter, cited: ReadonlySet<string>): T[] {
  const q = f.query.trim().toLowerCase();
  return items.filter(
    (i) =>
      (!f.kind || i.kind === f.kind) &&
      (!f.service || i.service === f.service) &&
      (!f.citedOnly || cited.has(i.id)) &&
      (!q || `${i.id} ${i.service} ${i.text}`.toLowerCase().includes(q)),
  );
}
