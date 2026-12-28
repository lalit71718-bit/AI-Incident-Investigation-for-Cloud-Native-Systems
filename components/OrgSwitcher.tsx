"use client";

import { useState } from "react";
import { makeApi } from "@/lib/api";
import type { Org, OrgRef } from "@/lib/session";

export function OrgSwitcher({ org, orgs }: { org: Org | null; orgs: OrgRef[] }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!org || orgs.length === 0) return null;

  async function change(id: string) {
    if (id === "new") return window.location.assign("/welcome");
    setBusy(true);
    setError("");
    try {
      await makeApi().send("POST", "/api/orgs/switch", { orgId: id });
      window.location.reload(); // everything on the page belongs to the old company
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <span className="min-w-0">
      <select
        aria-label="Company"
        value={org.id}
        disabled={busy}
        onChange={(e) => change(e.target.value)}
        className="max-w-[13rem] truncate rounded-md border border-[rgba(17,24,39,0.22)] bg-white px-3 py-2 text-xs font-bold outline-none focus:ring-2 focus:ring-[#a3197f] disabled:opacity-60"
      >
        {orgs.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        <option value="new">+ New company…</option>
      </select>
      {error && <span role="alert" className="ml-2 text-xs font-semibold text-[#a3197f]">{error}</span>}
    </span>
  );
}
