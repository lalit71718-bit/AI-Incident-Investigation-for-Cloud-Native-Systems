"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { makeApi } from "@/lib/api";

type Check = { id: string; name: string; url: string; state: "up" | "down" | "waiting"; since: string | null; incidentId: string | null; last: { at: string; ok: boolean; ms: number; said: string } | null };
type Data = { checks: Check[]; canManage: boolean; maxChecks: number; alerts: { email: boolean; slack: boolean; emailReady: boolean; youGetThem: boolean; muted: boolean } };

const field = "rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#fffdf6] px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-[#e048c4] disabled:opacity-60";
const small = "!px-4 !py-2 text-xs disabled:opacity-60";
const muted = "text-[rgba(5,5,5,0.68)]";
const time = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "medium" });
const LABEL = { up: "● Working", down: "✕ Not answering", waiting: "… First check soon" };

export function Monitoring({ orgId }: { orgId: string }) {
  const api = useMemo(() => makeApi(orgId), [orgId]);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [check, setCheck] = useState({ name: "", url: "" });
  const [slack, setSlack] = useState("");
  const [removing, setRemoving] = useState<string | null>(null);

  const load = useCallback(async (quiet = false) => {
    try {
      setData(await api.get("/api/monitoring"));
    } catch (e) {
      if (!quiet) setError((e as Error).message);
    }
  }, [api]);
  useEffect(() => {
    load();
    const t = setInterval(() => { if (!document.hidden) load(true); }, 20_000);
    return () => clearInterval(t);
  }, [load]);

  async function act(work: () => Promise<string>) {
    setBusy(true);
    setError("");
    setDone("");
    try {
      setDone(await work());
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }
  const alerts = (body: object, message: string) => act(async () => { await api.send("PATCH", "/api/monitoring/alerts", body); return message; });

  return (
    <div className="space-y-6">
      <div aria-live="polite">
        {error && <p role="alert" className="panel border-[#e048c4] px-4 py-3 text-sm font-semibold">{error}</p>}
        {done && !error && <p className="panel px-4 py-3 text-sm">{done}</p>}
      </div>
      {!data && !error && <p role="status" className="text-sm">Loading…</p>}
      {data && (
        <>
          <section aria-labelledby="live" className="panel p-6">
            <h2 id="live" className="font-display text-xl">Live checks</h2>
            <p className={`mt-1 text-sm ${muted}`}>Three failures in a row open an incident. Your code and passwords are not needed.</p>
            {data.checks.length ? (
              <ul className="mt-3 divide-y divide-[rgba(5,5,5,0.09)]">
                {data.checks.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                    <span className="min-w-0 break-words">
                      <span className={`badge mr-2 ${c.state === "down" ? "badge-ink" : ""}`}>{LABEL[c.state]}</span><b>{c.name}</b><br />
                      <span className={`break-all text-xs ${muted}`}>{c.url}</span><br />
                      <span className={`text-xs ${muted}`}>{c.last ? `Last check ${time(c.last.at)}: ${c.last.said}, ${c.last.ms} ms` : "Not checked since the server started."}</span>
                    </span>
                    <span className="flex flex-wrap gap-2">
                      {c.state === "down" && c.incidentId && <Link href={`/workbench?incident=${c.incidentId}`} className={`btn-primary ${small}`}>Open incident</Link>}
                      {data.canManage && (removing === c.id ? (
                        <>
                          <button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => { setRemoving(null); act(async () => { await api.send("DELETE", `/api/monitoring/checks/${c.id}`); return `${c.name} is no longer checked.`; }); }}>Yes, remove</button>
                          <button type="button" className={`btn-secondary ${small}`} onClick={() => setRemoving(null)}>Cancel</button>
                        </>
                      ) : <button type="button" disabled={busy} aria-label={`Remove: ${c.name}`} className={`btn-secondary ${small}`} onClick={() => setRemoving(c.id)}>Remove</button>)}
                    </span>
                  </li>
                ))}
              </ul>
            ) : <p className="mt-3 text-sm">Nothing is checked yet.{!data.canManage && " An owner or admin can add an address."}</p>}
            {data.canManage && data.checks.length < data.maxChecks && (
              <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); act(async () => { await api.send("POST", "/api/monitoring/checks", check); setCheck({ name: "", url: "" }); return "Added. The first check runs within a minute."; }); }}>
                <label className="max-w-full text-sm font-medium">Name<br /><input required minLength={2} maxLength={80} placeholder="Payment page" value={check.name} onChange={(e) => setCheck({ ...check, name: e.target.value })} className={`${field} mt-1 w-52 max-w-full`} /></label>
                <label className="max-w-full text-sm font-medium">Public address<br /><input required type="url" maxLength={300} placeholder="https://shop.example.com/health" value={check.url} onChange={(e) => setCheck({ ...check, url: e.target.value })} className={`${field} mt-1 w-80 max-w-full`} /></label>
                <button type="submit" disabled={busy} className={`btn-primary ${small}`}>Check this address</button>
              </form>
            )}
            <p className={`mt-3 text-xs ${muted}`}>Checks stop while the free AEGIS server sleeps. The time of the last check shows whether they are running.</p>
          </section>

          <section aria-labelledby="alerts" className="panel p-6">
            <h2 id="alerts" className="font-display text-xl">Who is told</h2>
            <p className={`mt-1 text-sm ${muted}`}>Only critical and high incidents send an alert.</p>

            <h3 className="mt-5 text-sm font-bold">Email <span className="badge ml-1">{!data.alerts.emailReady ? "Not set up" : data.alerts.email ? "On" : "Off"}</span></h3>
            <p className="mt-1 text-sm">Owners, admins, managers and SREs of your company get an email.</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {data.canManage && <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => alerts({ email: !data.alerts.email }, data.alerts.email ? "Alert emails are off for the company." : "Alert emails are on for the company.")}>{data.alerts.email ? "Switch off for everyone" : "Switch on"}</button>}
              {data.alerts.youGetThem && <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => act(async () => { await api.send("PATCH", "/api/monitoring/me", { muted: !data.alerts.muted }); return data.alerts.muted ? "You get alert emails again." : "You get no more alert emails from this company."; })}>{data.alerts.muted ? "Send them to me again" : "Not to me"}</button>}
            </div>

            <h3 id="slack-group" className="mt-5 scroll-mt-24 text-sm font-bold">Your company&apos;s Slack group <span className="badge ml-1">{data.alerts.slack ? "Connected" : "Not connected"}</span></h3>
            <p className="mt-1 text-sm">AEGIS posts there when something breaks, when someone takes it, and when a live check works again. Only your company&apos;s incidents go to this group.</p>
            {data.canManage ? data.alerts.slack ? (
              <button type="button" disabled={busy} className={`btn-secondary mt-2 ${small}`} onClick={() => alerts({ slackUrl: null }, "Slack is disconnected.")}>Disconnect Slack</button>
            ) : (
              <>
                <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm">
                  <li>In your company&apos;s Slack, create a channel, for example <b>aegis-alerts</b>, and add your engineers.</li>
                  <li>Open <a className="underline" href="https://api.slack.com/apps" target="_blank" rel="noreferrer">api.slack.com/apps</a>, choose <b>Create New App</b>, then <b>From scratch</b>. Name it AEGIS and choose your workspace.</li>
                  <li>Open <b>Incoming Webhooks</b>, switch it on and add a new webhook for that channel.</li>
                  <li>Copy the webhook address and paste it here.</li>
                </ol>
              <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); act(async () => { await api.send("PATCH", "/api/monitoring/alerts", { slackUrl: slack }); setSlack(""); return "Slack is connected. Send a test alert to try it."; }); }}>
                <label className="max-w-full text-sm font-medium">Webhook address from Slack<br /><input required type="password" autoComplete="off" placeholder="https://hooks.slack.com/services/…" value={slack} onChange={(e) => setSlack(e.target.value)} className={`${field} mt-1 w-96 max-w-full`} /></label>
                <button type="submit" disabled={busy} className={`btn-primary ${small}`}>Connect Slack</button>
                <p className={`w-full text-xs ${muted}`}>Keep this address secret: whoever has it can post to your group. A normal invite link to Slack does not work here. AEGIS can post, but cannot read your messages.</p>
              </form>
              </>
            ) : <p className="mt-1 text-sm">An owner or admin can connect it.</p>}

            {data.canManage && <div className="mt-6"><button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => act(async () => {
              const { results } = (await api.send("POST", "/api/monitoring/alerts/test")) as { results: { to: string; ok: boolean; note: string }[] };
              const bad = results.filter((r) => !r.ok);
              if (bad.length) throw new Error(bad.map((r) => `${r.to === "email" ? "Email" : r.to}: ${r.note}`).join(" "));
              return results.length ? `Test sent: ${results.map((r) => r.to).join(" and ")}. The email goes only to you.` : "Email is off and Slack is not connected, so nothing was sent.";
            })}>Send a test alert</button></div>}
          </section>
        </>
      )}
    </div>
  );
}
