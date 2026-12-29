import type { OrgRef } from "./session";

/** The way the server compares names: capitals and extra spaces make no difference. */
const plain = (name: string) => name.trim().split(/\s+/).join(" ").toLowerCase();

function utcTime(word: string, iso?: string): string {
  const d = iso ? new Date(iso) : null;
  return d && !Number.isNaN(d.getTime()) ? `${word} ${d.toISOString().slice(0, 16).replace("T", " ")} UTC` : "";
}
const siteOf = (o: OrgRef) => (o.site ? o.site.replace(/^https?:\/\//, "").replace(/\/$/, "") : "no website yet");

/** The list of companies. Only those that share a name get a second line, with the website and when they were made. */
export function companyItems(orgs: OrgRef[]): { id: string; label: string; hint?: string }[] {
  return orgs.map((o) => {
    if (!orgs.some((x) => x.id !== o.id && plain(x.name) === plain(o.name))) return { id: o.id, label: o.name };
    return { id: o.id, label: o.name, hint: [siteOf(o), utcTime("made", o.created)].filter(Boolean).join(" · ") };
  });
}

/** One line about a closed company. */
export const closedLine = (o: OrgRef & { closed: string }) => [siteOf(o), utcTime("closed", o.closed)].filter(Boolean).join(" · ");
