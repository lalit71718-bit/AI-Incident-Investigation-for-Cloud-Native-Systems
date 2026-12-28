"use client";

import { useEffect, useState } from "react";
import { makeApi } from "@/lib/api";

export type SlackState = { slack: boolean; slackButton: boolean; slackGroup: { channel: string; team: string; link: string } | null; slackInvite?: { link: string; at: string } | null };

const small = "!px-4 !py-2 text-[13px] disabled:opacity-60";
const muted = "text-ui-ink2";

const DAY = 86400000;

/** The owner saves the join link of the company's Slack, so that the team needs one click. */
function JoinLink({ invite, busy, save }: { invite: SlackState["slackInvite"]; busy: boolean; save: (link: string | null, message: string) => Promise<boolean> }) {
  const [link, setLink] = useState("");
  const [open, setOpen] = useState(false);
  const [now] = useState(() => Date.now());
  const old = !!invite && now - Date.parse(invite.at) > 29 * DAY;
  if (invite && !open) return (
    <div className="mt-4 border-t border-ui-line pt-4 text-sm">
      <p className="font-semibold">{old ? "! The join link of your team may have ended" : "✓ Your team can join with one click"}</p>
      <p className={`mt-1 text-xs ${muted}`}>Saved on {new Date(invite.at).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}. Slack usually ends such a link after 30 days. Then make a new one.</p>
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" disabled={busy} onClick={() => setOpen(true)} className={`btn-secondary ${small}`}>Change the link</button>
        <button type="button" disabled={busy} onClick={() => save(null, "The join link is removed.")} className={`btn-secondary ${small}`}>Remove the link</button>
      </div>
    </div>
  );
  return (
    <form className="mt-4 border-t border-ui-line pt-4 text-sm" onSubmit={(e) => { e.preventDefault(); save(link, "Saved. Everyone in your company now sees the join button.").then((ok) => { if (ok) { setLink(""); setOpen(false); } }); }}>
      <p className="font-semibold">Give your team a link to join</p>
      <ol className="mt-1.5 list-decimal space-y-1 pl-5">
        <li>In Slack, click the name of your workspace. Choose <b>Invite people</b>.</li>
        <li>Choose <b>Copy invite link</b>, and paste it here.</li>
      </ol>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="max-w-full font-medium">Invite link from Slack<br /><input required type="url" autoComplete="off" autoCapitalize="none" placeholder="https://join.slack.com/t/…" value={link} onChange={(e) => setLink(e.target.value)} className="mt-1 w-96 max-w-full min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus" /></label>
        <button type="submit" disabled={busy} className={`btn-primary ${small}`}>Save the link</button>
        {invite && <button type="button" onClick={() => setOpen(false)} className={`btn-secondary ${small}`}>Cancel</button>}
      </div>
      <p className={`mt-2 text-xs ${muted}`}>Everyone in your AEGIS company sees this link, and new people get it by email. Whoever has it can join your Slack.</p>
    </form>
  );
}

/** Connect, join or disconnect the company's Slack group. `back` is where the person continues after Slack. */
export function SlackGroup({ orgId, slack, canManage, back, act, busy }: {
  orgId: string; slack: SlackState; canManage: boolean; back: string; act: (work: () => Promise<string>) => Promise<void>; busy: boolean;
}) {
  const api = makeApi(orgId);
  const [url, setUrl] = useState("");
  useEffect(() => { if (window.location.hash === "#slack-group") document.getElementById("slack-group")?.scrollIntoView(); }, []); // this part appears after the page has loaded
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
      {(slack.slackGroup || slack.slackInvite) && (
        <div className="mt-3 text-sm">
          {slack.slackGroup && <p className="break-words">Channel <b>#{slack.slackGroup.channel}</b> in the Slack of <b>{slack.slackGroup.team}</b>.</p>}
          <div className="mt-2 flex flex-wrap gap-2">
            {slack.slackInvite && <a href={slack.slackInvite.link} target="_blank" rel="noreferrer" className={`btn-primary inline-flex ${small}`}>Join our Slack</a>}
            {slack.slackGroup && <a href={slack.slackGroup.link} target="_blank" rel="noreferrer" className={`${slack.slackInvite ? "btn-secondary" : "btn-primary"} inline-flex ${small}`}>Open the channel</a>}
          </div>
          <p className={`mt-1.5 text-xs ${muted}`}>{slack.slackInvite ? `New here? Join first${slack.slackGroup ? ", then open the channel" : ""}.` : canManage ? "This works only for people who are already in that Slack. For the others, add a join link below." : "This works only if you are already in that Slack. If not, ask your owner for a join link."}</p>
        </div>
      )}
      {!canManage ? !slack.slack && <p className="mt-1 text-sm">An owner or admin can connect it.</p>
        : slack.slack ? <button type="button" disabled={busy} className={`btn-secondary mt-2 ${small}`} onClick={() => change(null, "Slack is disconnected.")}>Disconnect Slack</button>
          : slack.slackButton ? (
            <>
              <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm">
                <li>You need a Slack of your company. None yet? <a href="https://slack.com/get-started#/createnew" target="_blank" rel="noreferrer" className="font-semibold underline">Create one for free</a>, then come back here.</li>
                <li>Click <b>Connect Slack</b>. If Slack shows <b>Sign in to your workspace</b>, write the short name of your Slack: the part before <b>.slack.com</b>.</li>
                <li>Click <b>Allow</b>. AEGIS then makes the alerts channel and brings you back.</li>
              </ol>
              <button type="button" disabled={busy} onClick={connect} className={`btn-primary mt-3 ${small}`}>Connect Slack</button>
              <p className={`mt-2 text-xs ${muted}`}>AEGIS can post, but cannot read your messages.</p>
              <details className="mt-2 text-sm"><summary className="cursor-pointer text-xs underline">Paste a webhook address instead</summary>{paste}</details>
            </>
          ) : paste}
      {canManage && (slack.slack || slack.slackInvite) && <JoinLink invite={slack.slackInvite} busy={busy} save={async (slackInvite, message) => { let ok = false; await act(async () => { await api.send("PATCH", "/api/monitoring/alerts", { slackInvite }); ok = true; return message; }); return ok; }} />}
    </>
  );
}
