"use client";

import { useState } from "react";
import { makeApi } from "@/lib/api";

export type SlackState = { slack: boolean; slackButton: boolean; slackGroup: { channel: string; team: string; link: string } | null };

const small = "!px-4 !py-2 text-xs disabled:opacity-60";
const muted = "text-[rgba(17,24,39,0.68)]";

/** Connect, join or disconnect the company's Slack group. `back` is where the person continues after Slack. */
export function SlackGroup({ orgId, slack, canManage, back, act, busy }: {
  orgId: string; slack: SlackState; canManage: boolean; back: string; act: (work: () => Promise<string>) => Promise<void>; busy: boolean;
}) {
  const api = makeApi(orgId);
  const [url, setUrl] = useState("");
  const change = (slackUrl: string | null, message: string) => act(async () => { await api.send("PATCH", "/api/monitoring/alerts", { slackUrl }); setUrl(""); return message; });

  async function connect() {
    await act(async () => {
      const d = await api.send("POST", "/api/monitoring/slack/start");
      try { sessionStorage.setItem("aegis-slack-back", back); } catch { /* then the Monitoring page follows */ }
      window.location.assign(d.url);
      return "Opening Slack…";
    });
  }

  const paste = (
    <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); change(url, "Slack is connected. Send a test alert to try it."); }}>
      <ol className="w-full list-decimal space-y-1 pl-5 text-sm">
        <li>In your company&apos;s Slack, create a channel, for example <b>aegis-alerts</b>, and add your engineers.</li>
        <li>Open <a className="underline" href="https://api.slack.com/apps" target="_blank" rel="noreferrer">api.slack.com/apps</a>, choose <b>Create New App</b>, then <b>From scratch</b>. Name it AEGIS and choose your workspace.</li>
        <li>Open <b>Incoming Webhooks</b>, switch it on and add a new webhook for that channel.</li>
        <li>Copy the webhook address and paste it here.</li>
      </ol>
      <label className="max-w-full text-sm font-medium">Webhook address from Slack<br /><input required type="password" autoComplete="off" placeholder="https://hooks.slack.com/services/…" value={url} onChange={(e) => setUrl(e.target.value)} className="mt-1 w-96 max-w-full rounded-lg border border-[rgba(17,24,39,0.15)] bg-white px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-[#a3197f]" /></label>
      <button type="submit" disabled={busy} className={`btn-secondary ${small}`}>Connect this address</button>
      <p className={`w-full text-xs ${muted}`}>Keep this address secret: whoever has it can post to your group. A normal invite link to Slack does not work here.</p>
    </form>
  );

  return (
    <>
      <p className="mt-1 text-sm">AEGIS posts there when something breaks, when someone takes it, and when a live check works again. Only your company&apos;s incidents go to this group.</p>
      {slack.slackGroup && (
        <div className="mt-3 text-sm">
          <p className="break-words">Channel <b>#{slack.slackGroup.channel}</b> in the Slack of <b>{slack.slackGroup.team}</b>.</p>
          <a href={slack.slackGroup.link} target="_blank" rel="noreferrer" className={`btn-primary mt-2 inline-flex ${small}`}>Join the alerts channel</a>
          <p className={`mt-1 text-xs ${muted}`}>Works for people who are already in that Slack.</p>
        </div>
      )}
      {!canManage ? !slack.slack && <p className="mt-1 text-sm">An owner or admin can connect it.</p>
        : slack.slack ? <button type="button" disabled={busy} className={`btn-secondary mt-2 ${small}`} onClick={() => change(null, "Slack is disconnected.")}>Disconnect Slack</button>
          : slack.slackButton ? (
            <>
              <button type="button" disabled={busy} onClick={connect} className={`btn-primary mt-3 ${small}`}>Connect Slack</button>
              <p className={`mt-2 text-xs ${muted}`}>Slack asks you to allow AEGIS. Then AEGIS makes the channel for you. It can post, but cannot read your messages.</p>
              <details className="mt-2 text-sm"><summary className="cursor-pointer text-xs underline">Paste a webhook address instead</summary>{paste}</details>
            </>
          ) : paste}
    </>
  );
}
