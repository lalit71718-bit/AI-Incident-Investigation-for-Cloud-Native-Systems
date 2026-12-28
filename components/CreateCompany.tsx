"use client";

import { useState } from "react";
import { makeApi } from "@/lib/api";

export function CreateCompany() {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await makeApi().send("POST", "/api/orgs", { name });
      window.location.assign("/start");
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4 text-sm">
      <label className="block font-medium">Company name
        <input required minLength={2} maxLength={80} autoComplete="organization" value={name} onChange={(e) => setName(e.target.value)} className="mt-1 w-full min-h-11 rounded-xl border border-[rgba(5,5,5,0.4)] bg-white px-3 py-2.5 outline-none focus:ring-2 focus:ring-[#e048c4]" />
      </label>
      {error && <p role="alert" className="text-xs font-semibold text-[#9a2318]">{error}</p>}
      <button type="submit" disabled={busy} className="btn-primary w-full justify-center disabled:opacity-60">{busy ? "Please wait…" : "Create company"}</button>
    </form>
  );
}
