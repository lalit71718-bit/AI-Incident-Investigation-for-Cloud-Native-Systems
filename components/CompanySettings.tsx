"use client";

import { Select } from "@/components/app/Picker";
import { ClosedCompanies } from "@/components/ClosedCompanies";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { makeApi } from "@/lib/api";
import { copyText } from "@/lib/copy";
import type { Org } from "@/lib/session";

type Role = { id: string; label: string; canGive: boolean };
type Workspace = {
  org: Org;
  you: string | null;
  sendsEmail?: boolean; // missing on an older server
  roles: Role[];
  members: { id: string; email: string; name: string; role: string }[];
  invitations: { id: string; email: string; role: string; status?: string; invitedBy: string; expiresAt: string }[]; // no status on an older server: all are waiting
};
type Sent = { email: string; link: string; validDays: number; emailed: boolean };

const field = "min-h-11 rounded-xl border border-ui-line2 bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus disabled:opacity-60";
const small = "!px-4 !py-2 text-[13px] disabled:opacity-60";

const STATUS: Record<string, string> = { pending: "Waiting", expired: "Expired", accepted: "Accepted", declined: "Declined", revoked: "Withdrawn" };

const ROLE_HELP: Record<string, string> = {
  owner: "Everything, including choosing other owners.",
  admin: "Everything except changing owners.",
  manager: "Investigate, review diagnoses and approve fixes.",
  sre: "Investigate, review diagnoses and approve fixes.",
  developer: "Submit alerts and investigate. Cannot approve.",
  auditor: "Read and download only.",
};

export function CompanySettings({ org }: { org: Org }) {
  const api = useMemo(() => makeApi(org.id), [org.id]);
  const [data, setData] = useState<Workspace | null>(null);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState(org.name);
  const [invite, setInvite] = useState({ email: "", role: "sre" });
  const [sent, setSent] = useState<Sent | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [closing, setClosing] = useState(false);
  const can = (p: string) => (data?.org ?? org).permissions.includes(p);

  const load = useCallback(async () => {
    try {
      setData(await api.get("/api/orgs/workspace"));
    } catch (e) {
      setError((e as Error).message);
    }
  }, [api]);
  useEffect(() => { load(); }, [load]);

  async function act(work: () => Promise<unknown>, message: string | (() => string)) {
    setBusy(true);
    setError("");
    setDone("");
    try {
      await work();
      setDone(typeof message === "string" ? message : message());
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  const label = (id: string) => data?.roles.find((r) => r.id === id)?.label ?? id;
  const mayChange = (role: string) => can("members:manage") && !!data?.roles.find((r) => r.id === role)?.canGive;
  const isOpen = (s = "pending") => s === "pending" || s === "expired";
  const waiting = (data?.invitations ?? []).filter((i) => isOpen(i.status)); // the accepted ones are in the list of people
  function deliver(path: string, body: object, what: string, after?: () => void) {
    setSent(null);
    let note = "";
    return act(async () => {
      const r = await api.send("POST", path, body);
      setSent({ email: r.email, validDays: r.validDays, emailed: !!r.emailed, link: `${window.location.origin}/invite#${r.token}` });
      note = r.emailNote ?? "Send the link below.";
      after?.();
    }, () => `${what} ${note}`);
  }
  const mail = sent && `mailto:${encodeURIComponent(sent.email)}?subject=${encodeURIComponent(`Join ${org.name} on AEGIS`)}&body=${encodeURIComponent(`You are invited to join ${org.name} on AEGIS. Open this private link within ${sent.validDays} days:\n\n${sent.link}`)}`;

  return (
    <div className="space-y-6">
      <div aria-live="polite">
        {error && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">{error}</p>}
        {done && !error && <p className="panel px-4 py-3 text-sm">{done}</p>}
      </div>
      {!data && !error && <p role="status" className="text-sm">Loading your company…</p>}
      {data && (
        <>
          <section aria-labelledby="co" className="panel p-6">
            <h2 id="co" className="font-display text-xl">Company</h2>
            <p className="mt-1 text-sm text-ui-ink2">Your role: <b>{data.org.roleLabel}</b>. {ROLE_HELP[data.org.role]}</p>
            {can("org:update") && (
              <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); act(async () => { await api.send("PATCH", "/api/orgs/current", { name }); window.location.reload(); }, "Name saved."); }}>
                <label className="max-w-full text-sm font-medium">Name<br /><input required minLength={2} maxLength={80} value={name} onChange={(e) => setName(e.target.value)} className={`${field} mt-1 w-72 max-w-full`} /></label>
                <button type="submit" disabled={busy || name.trim() === data.org.name} className={`btn-secondary ${small}`}>Save name</button>
              </form>
            )}
          </section>

          <section aria-labelledby="slack" className="panel flex flex-wrap items-center justify-between gap-3 p-6">
            <div className="min-w-0"><h2 id="slack" className="font-display text-xl">Slack group for alerts</h2><p className="mt-1 text-sm">{can("telemetry:manage") ? "Connect your company's own Slack, so that your engineers hear about problems at once." : "Join your company's Slack group to hear about problems at once."}</p></div>
            <Link href="/monitoring#slack-group" className="btn-secondary !px-4 !py-2 text-[13px]">Open Slack group</Link>
          </section>

          <section aria-labelledby="ppl" className="panel p-6">
            <h2 id="ppl" className="font-display text-xl">People ({data.members.length})</h2>
            <ul className="mt-3 divide-y divide-ui-line">
              {data.members.map((m) => {
                const me = m.id === data.you;
                return (
                  <li key={m.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                    <span className="min-w-0 break-words"><b>{m.name}</b>{me && " (you)"}<br /><span className="text-xs text-ui-ink2">{m.email}</span></span>
                    <span className="flex flex-wrap items-center gap-2">
                      {mayChange(m.role) ? (
                        <Select quiet label={`Role of ${m.name}`} disabled={busy} value={m.role} className="w-52" options={data.roles.filter((r) => r.canGive).map((r) => [r.id, r.label])}
                          onChange={(role) => { act(() => api.send("PATCH", `/api/orgs/members/${m.id}`, { role }), `${m.name} is now ${label(role)}.`); }} />
                      ) : <span className="badge">{label(m.role)}</span>}
                      {(me || mayChange(m.role)) && (removing === m.id ? (
                        <>
                          <button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => { setRemoving(null); act(async () => { await api.send("DELETE", `/api/orgs/members/${m.id}`); if (me) window.location.assign("/dashboard"); }, `${m.name} was removed.`); }}>{me ? "Yes, leave" : "Yes, remove"}</button>
                          <button type="button" className={`btn-secondary ${small}`} onClick={() => setRemoving(null)}>Cancel</button>
                        </>
                      ) : <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => setRemoving(m.id)}>{me ? "Leave" : "Remove"}</button>)}
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>

          {can("members:manage") && (
            <section aria-labelledby="inv" className="panel p-6">
              <h2 id="inv" className="font-display text-xl">Invite someone</h2>
              <p className="mt-1 text-sm text-ui-ink2">{data.sendsEmail ? "AEGIS sends an email with your company name, the role and a private link." : "AEGIS makes a private link and you send it. Emails are not set up on this server."}</p>
              <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={(e) => {
                e.preventDefault();
                deliver("/api/orgs/invitations", invite, "Invitation created.", () => setInvite({ ...invite, email: "" }));
              }}>
                <label className="max-w-full text-sm font-medium">Email<br /><input type="email" required value={invite.email} onChange={(e) => setInvite({ ...invite, email: e.target.value })} className={`${field} mt-1 w-72 max-w-full`} /></label>
                <Select label="Role" value={invite.role} onChange={(role) => setInvite({ ...invite, role })} options={data.roles.filter((r) => r.canGive).map((r) => [r.id, r.label])} className="w-52 text-sm font-medium" />
                <button type="submit" disabled={busy} className={`btn-primary ${small}`}>{data.sendsEmail ? "Send invitation" : "Create invitation link"}</button>
              </form>
              <p className="mt-2 text-xs text-ui-ink2">{ROLE_HELP[invite.role]}</p>
              {sent && (
                <div className="mt-4 rounded-2xl bg-ui-well p-4 text-sm">
                  <p>{sent.emailed && "If the email does not arrive, look in the spam folder or send the link yourself. "}<b>Link for {sent.email}</b> (valid for {sent.validDays} days, shown only now):</p>
                  <input readOnly aria-label="Invitation link" value={sent.link} onFocus={(e) => e.target.select()} className={`${field} font-mono-ui mt-2 w-full !text-xs`} />
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button type="button" className={`btn-ink ${small}`} onClick={() => copyText(sent.link).then(() => setDone("Link copied."), () => setError("Could not copy. Select the link and copy it."))}>Copy link</button>
                    <a href={mail!} className={`btn-secondary ${small}`}>Open in my email app</a>
                  </div>
                </div>
              )}
              {waiting.length > 0 && (
                <>
                  <h3 className="mt-6 text-sm font-bold">Open invitations</h3>
                  <ul className="mt-1 divide-y divide-ui-line text-sm">
                    {waiting.map((i) => (
                      <li key={i.id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                        <span className="min-w-0 break-words"><span className="badge mr-2">{STATUS[i.status ?? "pending"] ?? i.status}</span>{i.email} · {label(i.role)}{isOpen(i.status) && ` · ${i.status === "expired" ? "ended" : "until"} ${new Date(i.expiresAt).toLocaleDateString()}`}</span>
                        {isOpen(i.status) && (
                          <span className="flex flex-wrap gap-2">
                            {i.status && mayChange(i.role) && <button type="button" disabled={busy} aria-label={`${data.sendsEmail ? "Resend" : "New link"}: ${i.email}`} className={`btn-secondary ${small}`} onClick={() => deliver(`/api/orgs/invitations/${i.id}/resend`, {}, "New link made; the old one no longer works.")}>{data.sendsEmail ? "Resend" : "New link"}</button>}
                            <button type="button" disabled={busy} aria-label={`Withdraw: ${i.email}`} className={`btn-secondary ${small}`} onClick={() => { setSent(null); act(() => api.send("DELETE", `/api/orgs/invitations/${i.id}`), `Invitation for ${i.email} withdrawn.`); }}>Withdraw</button>
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          )}

          {can("org:close") && (
            <section aria-labelledby="close" className="panel p-6">
              <h2 id="close" className="font-display text-xl">Close company</h2>
              <p className="mt-1 text-sm text-ui-ink2"><b className="text-ui-ink">{data.org.name}</b> disappears from the list of {data.members.length > 1 ? `all ${data.members.length} people` : "companies"}. Its website checks, alerts, app data and invitations stop. Nothing is deleted: an owner can open it again.</p>
              <div className="mt-4 flex flex-wrap gap-2">
                {closing ? (
                  <>
                    <button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => act(async () => { await api.send("POST", "/api/orgs/close"); window.location.assign("/dashboard"); }, "Company closed.")}>Yes, close {data.org.name}</button>
                    <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => setClosing(false)}>Cancel</button>
                  </>
                ) : <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => setClosing(true)}>Close company</button>}
              </div>
            </section>
          )}
          <ClosedCompanies className="panel p-6" />
        </>
      )}
    </div>
  );
}
