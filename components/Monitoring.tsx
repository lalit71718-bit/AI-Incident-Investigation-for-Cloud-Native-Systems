"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { makeApi } from "@/lib/api";
import { CodeSources, DetectionPanel, type Source, type Watched } from "./Detection";
import { SlackGroup, type SlackState } from "./SlackGroup";

type Check = { id: string; name: string; url: string; state: "up" | "down" | "waiting"; since: string | null; incidentId: string | null; last: { at: string; ok: boolean; ms: number; said: string } | null };
type Data = { detection: Watched[]; code: Source[]; checks: Check[]; canManage: boolean; maxChecks: number; alerts: SlackState & { email: boolean; emailReady: boolean; youGetThem: boolean; muted: boolean } };

const field = "min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus disabled:opacity-60";
const small = "!px-4 !py-2 text-[13px] disabled:opacity-60";
const muted = "text-ui-ink2";
const time = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "medium" });
const TONE = { up: "text-ui-good", down: "text-ui-bad", waiting: "text-ui-warn" };
const LABEL = { up: "● Working", down: "✕ Not answering", waiting: "… First check soon" };

export function Monitoring({ orgId, server }: { orgId: string; server: string }) {
  const api = useMemo(() => makeApi(orgId), [orgId]);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [check, setCheck] = useState({ name: "", url: "" });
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
    <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
      <div aria-live="polite" className="empty:hidden lg:col-span-2">
        {error && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">{error}</p>}
        {done && !error && <p className="panel px-4 py-3 text-sm">{done}</p>}
      </div>
      {!data && !error && <p role="status" className="text-sm">Loading…</p>}
      {data && (
        <>
          <section aria-labelledby="live" className="panel p-6 lg:col-span-2">
            <h2 id="live" className="font-display text-xl">Is your website open?</h2>
            <p className={`mt-1 text-sm ${muted}`}>AEGIS opens these addresses every minute. If one does not answer three times in a row, your team gets an alarm. We do not need your code or passwords.</p>
            {data.checks.length ? (
              <ul className="mt-3 divide-y divide-ui-line">
                {data.checks.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                    <span className="min-w-0 break-words">
                      <span className={`mr-3 font-bold ${TONE[c.state]}`}>{LABEL[c.state]}</span><b>{c.name}</b><br />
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
            <p className={`mt-3 text-xs ${muted}`}>The free AEGIS server can fall asleep, and then it does not check. Look at the time of the last check.</p>
          </section>

          <DetectionPanel watched={data.detection} canManage={data.canManage} send={api.send} act={act} busy={busy} />
          <CodeSources sources={data.code} server={server} canManage={data.canManage} send={api.send} act={act} busy={busy} />

          <section aria-labelledby="rules" className="panel p-6">
            <h2 id="rules" className="font-display text-xl">When it alerts</h2>
            <ol className="mt-3 border-b border-ui-line text-sm leading-relaxed">
              {[["Every minute", "AEGIS opens each address once."], ["3 failures in a row", "AEGIS checks its own connection, then opens an incident and tells your team."], ["2 good answers in a row", "The trouble is over, and AEGIS says so."]].map(([when, what]) => (
                <li key={when} className="grid gap-x-5 border-t border-ui-line py-3 sm:grid-cols-[11.5rem_minmax(0,1fr)]"><b>{when}</b><span>{what}</span></li>
              ))}
            </ol>
            <p className={`mt-3 text-[13px] leading-relaxed ${muted}`}>Three failures, not one, so that a short hiccup wakes nobody. These rules are fixed for every company.</p>
          </section>

          <section aria-labelledby="alerts" className="panel p-6">
            <h2 id="alerts" className="font-display text-xl">Who gets the alarm?</h2>
            <p className={`mt-1 text-sm ${muted}`}>You get a message only when something serious breaks.</p>

            <h3 className="mt-5 text-sm font-bold">Email <span className="badge ml-1">{!data.alerts.emailReady ? "Not set up" : data.alerts.email ? "On" : "Off"}</span></h3>
            <p className="mt-1 text-sm">Every member of your company gets an email, at most 20 people. Each of them can switch it off.</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {data.canManage && <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => alerts({ email: !data.alerts.email }, data.alerts.email ? "Alert emails are off for the company." : "Alert emails are on for the company.")}>{data.alerts.email ? "Switch off for everyone" : "Switch on"}</button>}
              {data.alerts.youGetThem && <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => act(async () => { await api.send("PATCH", "/api/monitoring/me", { muted: !data.alerts.muted }); return data.alerts.muted ? "You get alert emails again." : "You get no more alert emails from this company."; })}>{data.alerts.muted ? "Send them to me again" : "Not to me"}</button>}
            </div>

            <h3 id="slack-group" className="mt-5 scroll-mt-24 text-sm font-bold">Your company&apos;s Slack group <span className="badge ml-1">{data.alerts.slack ? "Connected" : "Not connected"}</span></h3>
            <SlackGroup orgId={orgId} slack={data.alerts} canManage={data.canManage} back="/monitoring" act={act} busy={busy} />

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
