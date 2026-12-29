"use client";

import { useEffect, useState } from "react";
import { makeApi } from "@/lib/api";
import { closedLine } from "@/lib/companies";
import type { OrgRef } from "@/lib/session";

const api = makeApi();

/** The closed companies this person owns, each with a button to open it again. Shows nothing when there are none. */
export function ClosedCompanies({ className = "" }: { className?: string }) {
  const [list, setList] = useState<(OrgRef & { closed: string })[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { api.get("/api/orgs/closed").then((d) => setList(d.companies)).catch(() => {}); }, []); // an extra: the page works without it
  if (!list.length) return null;

  async function open(orgId: string) {
    setBusy(true);
    setError("");
    try {
      await api.send("POST", "/api/orgs/reopen", { orgId });
      window.location.assign("/dashboard");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="closed" className={className}>
      <h2 id="closed" className="font-display text-xl">Closed companies</h2>
      <ul className="mt-1 divide-y divide-current/15 text-sm">
        {list.map((o) => (
          <li key={o.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
            <span className="min-w-0 break-words"><b>{o.name}</b><br /><span className="text-xs">{closedLine(o)}</span></span>
            <button type="button" disabled={busy} aria-label={`Open again: ${o.name}, ${closedLine(o)}`} onClick={() => open(o.id)} className="btn-secondary !px-4 !py-2 text-[13px] disabled:opacity-60">Open again</button>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="mt-2 text-sm font-semibold">{error}</p>}
    </section>
  );
}
