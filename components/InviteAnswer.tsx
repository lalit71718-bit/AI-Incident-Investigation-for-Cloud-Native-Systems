"use client";

import { useEffect, useState } from "react";
import { makeApi } from "@/lib/api";

type Preview = { company: string; email: string; roleLabel: string; invitedBy: string; signedInAs: string | null };
const KEY = "aegis-invite";
const api = makeApi();

// The secret is after the # in the link, so it never reaches server logs. It is kept in this tab while the person signs in.
export function InviteAnswer() {
  const [token, setToken] = useState("");
  const [invite, setInvite] = useState<Preview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [declined, setDeclined] = useState(false);

  useEffect(() => {
    const t = window.location.hash.slice(1) || sessionStorage.getItem(KEY) || "";
    if (window.location.hash) {
      sessionStorage.setItem(KEY, t);
      window.history.replaceState(null, "", "/invite");
    }
    if (!t) return setError("This page needs the full invitation link. Open the link you were sent.");
    setToken(t);
    api.send("POST", "/api/invitations/preview", { token: t }).then(setInvite).catch((e) => setError((e as Error).message));
  }, []);

  async function answer(what: "accept" | "decline") {
    setBusy(true);
    setError("");
    try {
      await api.send("POST", `/api/invitations/${what}`, { token });
      sessionStorage.removeItem(KEY);
      if (what === "accept") window.location.assign("/dashboard");
      else setDeclined(true);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  async function otherAccount() {
    await fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    window.location.assign("/login?next=/invite");
  }

  if (declined) return <p role="status" className="text-sm">You declined the invitation. You can close this page.</p>;
  return (
    <div className="space-y-4 text-sm">
      {!invite && !error && <p role="status">Checking the invitation…</p>}
      {invite && (
        <p>
          <b>{invite.invitedBy}</b> invites <b>{invite.email}</b> to join <b>{invite.company}</b> as <b>{invite.roleLabel}</b>.
        </p>
      )}
      {error && <p role="alert" className="font-semibold text-[#9b1c7f]">{error}</p>}
      {invite && !invite.signedInAs && (
        <>
          <p>Sign in, or create an account, with <b>{invite.email}</b> to answer.</p>
          <a href="/login?next=/invite" className="btn-primary w-full justify-center">Sign in or create an account</a>
        </>
      )}
      {invite?.signedInAs && invite.signedInAs.toLowerCase() === invite.email.toLowerCase() && (
        <div className="flex flex-wrap gap-3">
          <button type="button" disabled={busy} onClick={() => answer("accept")} className="btn-primary disabled:opacity-60">Accept</button>
          <button type="button" disabled={busy} onClick={() => answer("decline")} className="btn-secondary disabled:opacity-60">Decline</button>
        </div>
      )}
      {invite?.signedInAs && invite.signedInAs.toLowerCase() !== invite.email.toLowerCase() && (
        <>
          <p>You are signed in as <b>{invite.signedInAs}</b>, but the invitation is for <b>{invite.email}</b>.</p>
          <button type="button" onClick={otherAccount} className="btn-primary w-full justify-center">Use another account</button>
        </>
      )}
    </div>
  );
}
