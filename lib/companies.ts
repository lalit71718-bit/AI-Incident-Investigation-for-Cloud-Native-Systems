import type { OrgRef } from "./session";

/** The way the server compares names: capitals and extra spaces make no difference. */
const plain = (name: string) => name.trim().split(/\s+/).join(" ").toLowerCase();

/** The list of companies. Only those that share a name get a second line, with the website and when they were made. */
export function companyItems(orgs: OrgRef[]): { id: string; label: string; hint?: string }[] {
  return orgs.map((o) => {
    if (!orgs.some((x) => x.id !== o.id && plain(x.name) === plain(o.name))) return { id: o.id, label: o.name };
    const made = o.created ? new Date(o.created) : null;
    const when = made && !Number.isNaN(made.getTime()) ? `made ${made.toISOString().slice(0, 16).replace("T", " ")} UTC` : "";
    const site = o.site ? o.site.replace(/^https?:\/\//, "").replace(/\/$/, "") : "no website yet";
    return { id: o.id, label: o.name, hint: [site, when].filter(Boolean).join(" · ") };
  });
}
