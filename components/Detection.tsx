"use client";

import Link from "next/link";
import { useState } from "react";
import { SourceBadge } from "./Telemetry";

export type Watched = { environment: string; source: "live" | "synthetic"; watch: boolean; incidentId: string | null; last: string | null; state: string };
type Act = (work: () => Promise<string>) => Promise<void>;
type Send = (method: "POST" | "PATCH" | "DELETE", url: string, body?: unknown) => Promise<unknown>;

const small = "!px-4 !py-2 text-xs disabled:opacity-60";
const muted = "text-[rgba(17,24,39,0.68)]";
const time = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "medium" });
const STATE: Record<string, string> = {
  ok: "● Nothing unusual", trouble: "✕ Trouble", suspicious: "… Something looks odd, looking again", learning: "… Learning what is normal", waiting: "… First look soon",
  "no data": "– No data arrives", off: "– Switched off", "too much data": "! Too much data to watch",
};

export function DetectionPanel({ watched, canManage, send, act, busy }: { watched: Watched[]; canManage: boolean; send: Send; act: Act; busy: boolean }) {
  return (
    <section aria-labelledby="detection" className="panel p-6">
      <h2 id="detection" className="font-display text-xl">Is every part of your app healthy?</h2>
      <p className={`mt-1 text-sm ${muted}`}>Once a minute AEGIS checks every part that sends data. It looks for errors, slow answers, crashes, full memory, a busy processor, and silence. It compares with the last half hour.</p>
      {watched.length ? (
        <ul className="mt-3 divide-y divide-[rgba(17,24,39,0.09)]">
          {watched.map((w) => (
            <li key={`${w.environment} ${w.source}`} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <span className="min-w-0 break-words">
                <span className={`badge mr-2 ${w.state === "trouble" ? "badge-bad" : w.state === "ok" ? "badge-good" : w.state === "suspicious" || w.state === "too much data" ? "badge-warn" : ""}`}>{STATE[w.state] ?? w.state}</span><b>{w.environment}</b> <SourceBadge s={w.source} /><br />
                <span className={`text-xs ${muted}`}>{w.last ? `Last look ${time(w.last)}` : "Not looked at since the server started."}</span>
              </span>
              <span className="flex flex-wrap gap-2">
                {w.incidentId && <Link href={`/workbench?incident=${w.incidentId}`} className={`btn-primary ${small}`}>Open incident</Link>}
                {canManage && <button type="button" disabled={busy} aria-label={`${w.watch ? "Switch off" : "Switch on"}: ${w.environment}`} className={`btn-secondary ${small}`} onClick={() => act(async () => {
                  await send("PATCH", "/api/monitoring/detection", { environment: w.environment, source: w.source, watch: !w.watch });
                  return `Automatic detection for ${w.environment} is ${w.watch ? "off" : "on"}.`;
                })}>{w.watch ? "Switch off" : "Switch on"}</button>}
              </span>
            </li>
          ))}
        </ul>
      ) : <p className="mt-3 text-sm">Your app does not send data yet. {canManage ? <><Link href="/start" className="font-semibold underline">Connect your app</Link>. Then AEGIS starts to watch by itself.</> : "An owner or admin can connect it on the set-up page."}</p>}
      <p className={`mt-3 text-xs ${muted}`}>AEGIS sees only what your app sends, and it can miss very small problems. It names the likely cause, a person has to check it. It never repairs anything by itself.</p>
    </section>
  );
}

export type Source = { id: string; repo: string | null; last: string | null };

export function CodeSources({ sources, server, canManage, send, act, busy }: { sources: Source[]; server: string; canManage: boolean; send: Send; act: Act; busy: boolean }) {
  const [made, setMade] = useState<{ id: string; path: string; secret: string } | null>(null);
  const [copied, setCopied] = useState("");
  const [removing, setRemoving] = useState<string | null>(null);
  const copy = (what: string, text: string) => navigator.clipboard.writeText(text).then(() => setCopied(`${what} copied.`), () => setCopied("Could not copy. Select the text and copy it."));
  const line = (name: string, text: string) => (
    <div className="mt-3 flex flex-wrap items-end gap-2">
      <label className="min-w-0 flex-1 text-xs font-bold">{name}<br /><input readOnly value={text} onFocus={(e) => e.target.select()} className="font-mono-ui mt-1 w-full rounded-lg border border-[rgba(17,24,39,0.15)] bg-white px-3 py-2 text-xs font-normal" /></label>
      <button type="button" className={`btn-ink ${small}`} onClick={() => copy(name, text)} aria-label={`Copy: ${name}`}>Copy</button>
    </div>
  );
  return (
    <section aria-labelledby="code" className="panel p-6">
      <h2 id="code" className="font-display text-xl">What did we change? (GitHub)</h2>
      <p className={`mt-1 text-sm ${muted}`}>Many problems start after a change. AEGIS shows which change came just before the problem. It gets only the names of the changed files, who changed them and when. It cannot see or change your code.</p>
      {sources.length > 0 && (
        <ul className="mt-3 divide-y divide-[rgba(17,24,39,0.09)]">
          {sources.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <span className="min-w-0 break-words"><span className={`badge mr-2 ${s.last ? "badge-good" : ""}`}>{s.last ? "● Connected" : "… Waiting for GitHub"}</span><b>{s.repo ?? "New repository"}</b><br /><span className={`text-xs ${muted}`}>{s.last ? `Last message ${time(s.last)}` : "GitHub has not sent anything yet."}</span></span>
              {canManage && (removing === s.id ? (
                <span className="flex gap-2">
                  <button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => { setRemoving(null); if (made?.id === s.id) setMade(null); act(async () => { await send("DELETE", `/api/monitoring/github/${s.id}`); return "Removed. Delete the webhook in GitHub too."; }); }}>Yes, remove it and its changes</button>
                  <button type="button" className={`btn-secondary ${small}`} onClick={() => setRemoving(null)}>Cancel</button>
                </span>
              ) : <button type="button" disabled={busy} aria-label={`Remove: ${s.repo ?? "new repository"}`} className={`btn-secondary ${small}`} onClick={() => setRemoving(s.id)}>Remove</button>)}
            </li>
          ))}
        </ul>
      )}
      {made ? (
        <div role="status" className="mt-4 rounded-lg bg-[rgba(163,25,127,0.07)] p-4 text-sm">
          <ol className="list-decimal space-y-1 pl-5">
            <li>On GitHub, open your repository, then <b>Settings</b> → <b>Webhooks</b> → <b>Add webhook</b>.</li>
            <li>Paste the two values below. Leave everything else as it is.</li>
            <li>Choose <b>Add webhook</b>. This page then shows the repository as connected.</li>
          </ol>
          {line("Payload URL", `${server}${made.path}`)}
          {line("Secret", made.secret)}
          <p className="mt-2 text-xs">The secret is shown only now. <span aria-live="polite">{copied}</span></p>
          <button type="button" className={`btn-secondary mt-3 ${small}`} onClick={() => { setMade(null); setCopied(""); act(async () => ""); }}>Done</button>
        </div>
      ) : canManage ? <button type="button" disabled={busy} className={`btn-primary mt-4 ${small}`} onClick={() => act(async () => { setMade((await send("POST", "/api/monitoring/github")) as { id: string; path: string; secret: string }); return ""; })}>Connect a repository</button>
        : !sources.length && <p className="mt-3 text-sm">An owner or admin can connect a repository.</p>}
    </section>
  );
}
