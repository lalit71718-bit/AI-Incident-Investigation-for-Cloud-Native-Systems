"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { fullAddress, makeApi } from "@/lib/api";
import { coverage, doneSteps, type SetupState } from "@/lib/setupSteps";
import { SlackGroup, type SlackState } from "./SlackGroup";
import { TelemetrySetup } from "./TelemetrySetup";
import { takenBy, WebsiteTaken, type Taken } from "./WebsiteTaken";

type Data = { checks: { id: string; name: string; url: string }[]; canManage: boolean; alerts: SlackState };

function Step({ n, title, done, children }: { n: number; title: string; done: boolean; children: React.ReactNode }) {
  return (
    <section aria-label={title} className="panel p-6">
      <h2 className="font-display text-xl">{n}. {title} {done && <span className="badge ml-1 align-middle">✓ Done</span>}</h2>
      {children}
    </section>
  );
}

export function Setup({ orgId, endpoint }: { orgId: string; endpoint: string }) {
  const api = useMemo(() => makeApi(orgId), [orgId]);
  const [data, setData] = useState<Data | null>(null);
  const [state, setState] = useState<SetupState | null>(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [taken, setTaken] = useState<Taken | null>(null);

  const load = useCallback(async () => {
    try {
      const [d, s] = await Promise.all([api.get("/api/monitoring"), api.get("/api/setup")]);
      setData(d); setState(s);
    } catch (e) { setError((e as Error).message); }
  }, [api]);
  useEffect(() => {
    load();
    // The page notices by itself when the first data arrives.
    const t = setInterval(() => { if (!document.hidden) api.get("/api/setup").then(setState, () => { /* the next try follows */ }); }, 10_000);
    return () => clearInterval(t);
  }, [load, api]);

  async function act(work: () => Promise<string>) {
    setBusy(true); setError(""); setNote(""); setTaken(null);
    try { setNote(await work()); await load(); } catch (e) { const t = takenBy(e); if (t) setTaken(t); else setError((e as Error).message); }
    setBusy(false);
  }
  /** "shop.example.com" is enough; the name comes from the address. */
  const add = () => act(async () => {
    const full = fullAddress(url);
    let name = "Website";
    try { name = new URL(full).hostname.replace(/^www\./, "").slice(0, 80); } catch { /* the server explains what is wrong */ }
    await api.send("POST", "/api/monitoring/checks", { name, url: full });
    setUrl("");
    return "Added. AEGIS opens it every minute.";
  });

  const done = state && doneSteps(state);
  return (
    <div className="space-y-5">
      <div aria-live="polite">
        {error && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">{error}</p>}
        {note && !error && <p className="panel px-4 py-3 text-sm">{note}</p>}
      </div>
      {!data || !state ? !error && <p role="status" className="text-sm">Loading…</p> : (
        <>
          <section aria-label="Progress" className="panel p-6">
            <p className="text-sm font-semibold">{Object.values(done!).filter(Boolean).length} of 4 steps done</p>
            <div className="mt-2 grid grid-cols-4 gap-1.5" aria-hidden="true">{Object.entries(done!).map(([k, on]) => <span key={k} className={`h-2.5 rounded-full ${on ? "bg-ui-brand" : "bg-ui-track"}`} />)}</div>
            <p className="mt-3 text-sm" aria-live="polite">{coverage(state).text}</p>
          </section>
          <Step n={1} title="Your website" done={data.checks.length > 0}>
            <p className="mt-1 text-sm">AEGIS opens your website every minute and tells you when it stops working.</p>
            {data.checks.map((c) => <p key={c.id} className="mt-2 break-all text-sm"><b>{c.url}</b></p>)}
            {!data.checks.length && !data.canManage && <p className="mt-2 text-sm">An owner or admin can add it.</p>}
            {!data.checks.length && data.canManage && (
              <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); add(); }}>
                <label className="max-w-full text-sm font-medium">Address of your website<br /><input required maxLength={300} inputMode="url" autoCapitalize="none" placeholder="shop.example.com" value={url} onChange={(e) => setUrl(e.target.value)} className="mt-1 w-80 max-w-full min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus" /></label>
                <button type="submit" disabled={busy} className="btn-primary !px-4 !py-2 text-[13px] disabled:opacity-60">Add</button>
              </form>
            )}
            {taken && <WebsiteTaken taken={taken} onClose={() => { setTaken(null); setUrl(""); }} />}
          </Step>
          <Step n={2} title="Your app" done={done!.telemetry}>
            <TelemetrySetup orgId={orgId} state={state} endpoint={endpoint} act={act} busy={busy} />
          </Step>
          <Step n={3} title="Your Slack" done={data.alerts.slack}>
            <SlackGroup orgId={orgId} slack={data.alerts} canManage={data.canManage} back="/start" act={act} busy={busy} />
          </Step>
          <Step n={4} title="Your team" done={done!.people}>
            <p className="mt-1 text-sm">They get an email with the invitation{data.alerts.slackGroup ? " and the link to the Slack channel" : ""}. After that, every member gets an email when something serious breaks{data.alerts.slack ? " and can read them in Slack" : ""}.</p>
            {data.canManage ? <Link href="/company#inv" className="btn-secondary mt-3 !px-4 !py-2 text-[13px]">Invite people</Link> : <p className="mt-2 text-sm">Owners and admins can invite people.</p>}
          </Step>
          <Link href="/dashboard" className="btn-ink !px-5 !py-2.5 text-sm">Go to the dashboard</Link>
        </>
      )}
    </div>
  );
}
