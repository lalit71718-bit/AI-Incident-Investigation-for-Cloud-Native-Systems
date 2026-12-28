"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { makeApi } from "@/lib/api";
import { SlackGroup, type SlackState } from "./SlackGroup";

type Data = { checks: { id: string; name: string; url: string }[]; canManage: boolean; alerts: SlackState };

function Step({ n, title, done, children }: { n: number; title: string; done: boolean; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="panel p-6">
      <h2 className="font-display text-xl">{n}. {title} {done && <span className="badge ml-1 align-middle">✓ Done</span>}</h2>
      {children}
    </section>
  );
}

export function Setup({ orgId }: { orgId: string }) {
  const api = useMemo(() => makeApi(orgId), [orgId]);
  const [data, setData] = useState<Data | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    try { setData(await api.get("/api/monitoring")); } catch (e) { setError((e as Error).message); }
  }, [api]);
  useEffect(() => { load(); }, [load]);

  async function act(work: () => Promise<string>) {
    setBusy(true); setError(""); setNote("");
    try { setNote(await work()); await load(); } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  /** "shop.example.com" is enough; the name comes from the address. */
  const add = () => act(async () => {
    const full = /^https?:\/\//i.test(url.trim()) ? url.trim() : `https://${url.trim()}`;
    let name = "Website";
    try { name = new URL(full).hostname.replace(/^www\./, "").slice(0, 80); } catch { /* the server explains what is wrong */ }
    await api.send("POST", "/api/monitoring/checks", { name, url: full });
    setUrl("");
    return "Added. AEGIS opens it every minute.";
  });

  return (
    <div className="space-y-5">
      <div aria-live="polite">
        {error && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">{error}</p>}
        {note && !error && <p className="panel px-4 py-3 text-sm">{note}</p>}
      </div>
      {!data ? !error && <p role="status" className="text-sm">Loading…</p> : (
        <>
          <Step n={1} title="Your website" done={data.checks.length > 0}>
            <p className="mt-1 text-sm">AEGIS opens it every minute and tells you when it stops working.</p>
            {data.checks.map((c) => <p key={c.id} className="mt-2 break-all text-sm"><b>{c.url}</b></p>)}
            {!data.checks.length && (
              <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); add(); }}>
                <label className="max-w-full text-sm font-medium">Address of your website<br /><input required maxLength={300} inputMode="url" autoCapitalize="none" placeholder="shop.example.com" value={url} onChange={(e) => setUrl(e.target.value)} className="mt-1 w-80 max-w-full min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus" /></label>
                <button type="submit" disabled={busy} className="btn-primary !px-4 !py-2 text-[13px] disabled:opacity-60">Add</button>
              </form>
            )}
          </Step>
          <Step n={2} title="Your Slack" done={data.alerts.slack}>
            <SlackGroup orgId={orgId} slack={data.alerts} canManage={data.canManage} back="/start" act={act} busy={busy} />
          </Step>
          <Step n={3} title="Your engineers" done={false}>
            <p className="mt-1 text-sm">They get an email with the invitation{data.alerts.slackGroup ? " and the link to the Slack channel" : ""}.</p>
            <Link href="/company#inv" className="btn-secondary mt-3 !px-4 !py-2 text-[13px]">Invite people</Link>
          </Step>
          <Link href="/dashboard" className="btn-ink !px-5 !py-2.5 text-sm">Go to the dashboard</Link>
        </>
      )}
    </div>
  );
}
