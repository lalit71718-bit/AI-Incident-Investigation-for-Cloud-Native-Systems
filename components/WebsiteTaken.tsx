"use client";

import { useState } from "react";
import { makeApi, type ApiError } from "@/lib/api";

export type Taken = { site: string; companies: { id: string; name: string; since: string; incidents: number; canManage: boolean }[] };
/** What the server says when a website already belongs to a company, or null for every other error. */
export const takenBy = (e: unknown): Taken | null => ((e as ApiError).code === "website_taken" ? ((e as ApiError).data as unknown as Taken) : null);

/** The website is on AEGIS already: open that company with its history instead of setting up the same project again. */
export function WebsiteTaken({ taken, onClose }: { taken: Taken; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const mine = taken.companies;

  async function open(id: string) {
    setBusy(true);
    setError("");
    try {
      await makeApi().send("POST", "/api/orgs/switch", { orgId: id });
      window.location.assign("/dashboard");
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div role="alert" className="mt-3 w-full rounded-2xl border border-current/25 p-4 text-sm">
      <p className="font-bold">{mine.length ? "You are already on AEGIS with this website" : "This website is already on AEGIS"}</p>
      {mine.length ? (
        <>
          <p className="mt-1"><b className="break-all">{taken.site}</b> is set up in {mine.length === 1 ? "this company" : "these companies"}. Open it to go on with its incidents, Slack and team.</p>
          <ul className="mt-3 space-y-2">
            {mine.map((c) => (
              <li key={c.id}>
                <button type="button" disabled={busy} onClick={() => open(c.id)} className="btn-primary max-w-full !px-4 !py-2 text-left text-[13px] disabled:opacity-60">Open {c.name}</button>
                <span className="mt-1 block text-xs">{c.incidents === 1 ? "1 incident" : `${c.incidents} incidents`}, created {new Date(c.since).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-xs">{mine.some((c) => c.canManage) ? "Want to use the website in another company? Remove it on the Monitoring page of every company that has it. Their history stays there." : "Only an owner or admin of that company can free the website for another one."}</p>
        </>
      ) : (
        <>
          <p className="mt-1"><b className="break-all">{taken.site}</b> belongs to a company you are not a member of. To use it with its history, ask its owner for an invitation.</p>
          <p className="mt-2 text-xs">Is it your website and nobody in your team set it up? Then ask the people who run AEGIS.</p>
        </>
      )}
      {error && <p className="mt-2 text-xs font-semibold">{error}</p>}
      <button type="button" onClick={onClose} className="mt-3 min-h-6 text-xs font-semibold underline">Use a different website</button>
    </div>
  );
}
