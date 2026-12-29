"use client";

import { useState } from "react";
import { makeApi } from "@/lib/api";
import { Picker } from "./app/Picker";
import { companyItems } from "@/lib/companies";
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
    <div className="min-w-0">
      <Picker label="Company" value={org.id} disabled={busy} onPick={change} groups={[{ items: companyItems(orgs) }, { items: [{ id: "new", label: "New company…" }] }]} />
      {error && <span role="alert" className="mt-1 block text-[13px] font-semibold text-ui-bad">{error}</span>}
    </div>
  );
}
