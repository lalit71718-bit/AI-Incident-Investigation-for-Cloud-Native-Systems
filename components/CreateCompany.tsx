"use client";

import { useState } from "react";
import { fullAddress, makeApi } from "@/lib/api";
import { takenBy, WebsiteTaken, type Taken } from "./WebsiteTaken";

export function CreateCompany() {
  const [name, setName] = useState("");
  const [website, setWebsite] = useState("");
  const [taken, setTaken] = useState<Taken | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setTaken(null);
    try {
      await makeApi().send("POST", "/api/orgs", { name, website: website.trim() ? fullAddress(website) : null });
      window.location.assign("/start");
    } catch (err) {
      const t = takenBy(err);
      if (t) setTaken(t); else setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4 text-sm">
      <label className="block font-medium">Company name
        <input required minLength={2} maxLength={80} autoComplete="organization" value={name} onChange={(e) => setName(e.target.value)} className="mt-1 w-full min-h-11 rounded-xl border border-[rgba(5,5,5,0.4)] bg-white px-3 py-2.5 outline-none focus:ring-2 focus:ring-[#e048c4]" />
      </label>
      <label className="block font-medium">Website of your project <span className="font-normal">(optional)</span>
        <input maxLength={290} inputMode="url" autoCapitalize="none" placeholder="shop.example.com" aria-describedby="website-hint" value={website} onChange={(e) => { setWebsite(e.target.value); setTaken(null); }} className="mt-1 w-full min-h-11 rounded-xl border border-[rgba(5,5,5,0.4)] bg-white px-3 py-2.5 outline-none focus:ring-2 focus:ring-[#e048c4]" />
        <span id="website-hint" className="mt-1 block text-xs font-normal text-[rgba(5,5,5,0.68)]">AEGIS opens it every minute. A website can belong to one company only.</span>
      </label>
      {taken && <WebsiteTaken taken={taken} onClose={() => { setTaken(null); setWebsite(""); }} />}
      {error && <p role="alert" className="text-xs font-semibold text-[#9a2318]">{error}</p>}
      <button type="submit" disabled={busy} className="btn-primary w-full justify-center disabled:opacity-60">{busy ? "Please wait…" : "Create company"}</button>
    </form>
  );
}
