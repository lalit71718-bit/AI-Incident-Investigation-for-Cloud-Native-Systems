"use client";

import { useState } from "react";
import { makeApi } from "@/lib/api";

export type SlackState = { slack: boolean; slackButton: boolean; slackGroup: { channel: string; team: string; link: string; invite: string | null } | null };

const small = "!px-4 !py-2 text-[13px] disabled:opacity-60";
const muted = "text-ui-ink2";
const SIGN_IN = "https://slack.com/signin"; // asks for an email address; the page of the button would ask for the name of a workspace

/** Connect, join or disconnect the company's Slack group. `back` is where the person continues after Slack. */
export function SlackGroup({ orgId, slack, canManage, back, act, busy }: {
  orgId: string; slack: SlackState; canManage: boolean; back: string; act: (work: () => Promise<string>) => Promise<void>; busy: boolean;
}) {
  const api = makeApi(orgId);
  const [url, setUrl] = useState("");
  const [invite, setInvite] = useState("");
  const saveInvite = (slackInvite: string | null, message: string) => act(async () => { await api.send("PATCH", "/api/monitoring/alerts", { slackInvite }); setInvite(""); return message; });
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
      <label className="max-w-full text-sm font-medium">Webhook address from Slack<br /><input required type="password" autoComplete="off" placeholder="https://hooks.slack.com/services/…" value={url} onChange={(e) => setUrl(e.target.value)} className="mt-1 w-96 max-w-full min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus" /></label>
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
          <div className="mt-2 flex flex-wrap gap-2">
            {slack.slackGroup.invite && <a href={slack.slackGroup.invite} target="_blank" rel="noreferrer" className={`btn-primary ${small}`}>1. Join our Slack</a>}
            <a href={slack.slackGroup.link} target="_blank" rel="noreferrer" className={`${slack.slackGroup.invite ? "btn-secondary" : "btn-primary"} ${small}`}>{slack.slackGroup.invite ? "2. Open the alerts channel" : "Join the alerts channel"}</a>
          </div>
          <p className={`mt-1 text-xs ${muted}`}>{slack.slackGroup.invite ? "Already in this Slack? Then use only the second button." : "Works for people who are already in that Slack."} Does it ask for a workspace? <a href={SIGN_IN} target="_blank" rel="noreferrer" className="underline">Sign in to Slack</a> first.</p>
          {canManage && (slack.slackGroup.invite
            ? <button type="button" disabled={busy} className="mt-2 text-xs underline" onClick={() => saveInvite(null, "The invite link is removed.")}>Remove the invite link</button>
            : (
              <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); saveInvite(invite, "Saved. Your team now joins with one click."); }}>
                <p className="w-full"><b>Let your team join with one click</b><br /><span className={muted}>In Slack, click the name of your workspace, then <b>Invite people</b>, then <b>Copy invite link</b>. Paste it here. Only members of your company see it.</span></p>
                <label className="max-w-full text-sm font-medium">Invite link from Slack<br /><input required type="url" autoComplete="off" placeholder="https://join.slack.com/t/…" value={invite} onChange={(e) => setInvite(e.target.value)} className="mt-1 w-96 max-w-full min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus" /></label>
                <button type="submit" disabled={busy} className={`btn-secondary ${small}`}>Save link</button>
              </form>
            ))}
        </div>
      )}
      {!canManage ? !slack.slack && <p className="mt-1 text-sm">An owner or admin can connect it.</p>
        : slack.slack ? <button type="button" disabled={busy} className={`btn-secondary mt-2 ${small}`} onClick={() => change(null, "Slack is disconnected.")}>Disconnect Slack</button>
          : slack.slackButton ? (
            <>
              <ol className="mt-3 space-y-4 text-sm">
                <li>
                  <b>1. Sign in to Slack in this browser</b>
                  <p className={muted}>Use your email or Google. You do not need a workspace name. Open your Slack in the browser, not in the app, then come back here.</p>
                  <a href={SIGN_IN} target="_blank" rel="noreferrer" className={`btn-secondary mt-2 inline-flex ${small}`}>Sign in to Slack</a>
                  <p className={`mt-1 text-xs ${muted}`}>No Slack yet? <a href="https://slack.com/get-started" target="_blank" rel="noreferrer" className="underline">Create one for free</a>.</p>
                </li>
                <li>
                  <b>2. Connect AEGIS</b>
                  <p className={muted}>Choose <b>Allow</b>. AEGIS makes the alerts channel and adds you to it. It can post, but cannot read your messages.</p>
                  <button type="button" disabled={busy} onClick={connect} className={`btn-primary mt-2 ${small}`}>Connect Slack</button>
                  <p className={`mt-1 text-xs ${muted}`}>Does Slack ask for a workspace address? Then step 1 is still missing.</p>
                </li>
              </ol>
              <details className="mt-2 text-sm"><summary className="cursor-pointer text-xs underline">Paste a webhook address instead</summary>{paste}</details>
            </>
          ) : paste}
    </>
  );
}
