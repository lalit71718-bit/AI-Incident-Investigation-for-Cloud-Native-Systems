"use client";

import { useEffect, useState } from "react";

type Mode = "login" | "signup";

// Only one known page, so that a crafted link cannot send people to another site after signing in.
const after = () => (new URLSearchParams(window.location.search).get("next") === "/invite" ? "/invite" : "/dashboard");

export function AuthForm() {
  const [mode, setMode] = useState<Mode>("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [server, setServer] = useState<"checking" | "waking" | "ready">("checking");

  // Wakes a sleeping API while the visitor is still typing, and says so if it takes a while.
  useEffect(() => {
    let live = true;
    const slow = setTimeout(() => live && setServer("waking"), 1500);
    fetch("/api/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (live && d && (d.user || d.authRequired === false)) window.location.replace(after()); })
      .catch(() => {})
      .finally(() => { clearTimeout(slow); if (live) setServer("ready"); });
    return () => { live = false; clearTimeout(slow); };
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/auth/${mode}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(mode === "signup" ? form : { email: form.email, password: form.password }),
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(d.error || `Something went wrong (${res.status}).`);
        setBusy(false);
        return;
      }
      window.location.assign(after()); // full navigation so the server reads the new session cookie
    } catch {
      setError("The server could not be reached. The free API may be waking up: wait a minute and try again.");
      setBusy(false);
    }
  }

  const field = "mt-1 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2.5 outline-none focus:ring-2 focus:ring-[#e048c4]";

  return (
    <form onSubmit={submit} className="space-y-4 text-sm" noValidate>
      <div className="flex gap-2 rounded-full border border-[rgba(5,5,5,0.15)] p-1 text-xs font-bold" role="tablist" aria-label="Sign in or create an account">
        {(["login", "signup"] as Mode[]).map((m) => (
          <button
            key={m}
            type="button"
            role="tab"
            aria-selected={mode === m}
            onClick={() => { setMode(m); setError(null); }}
            className={`flex-1 rounded-full px-4 py-2 transition ${mode === m ? "bg-[#050505] text-[#ece8dc]" : "text-[rgba(5,5,5,0.68)] hover:bg-[rgba(224,72,196,0.14)]"}`}
          >
            {m === "login" ? "Sign in" : "Create account"}
          </button>
        ))}
      </div>

      {mode === "signup" && (
        <label className="block font-medium">Name
          <input type="text" autoComplete="name" maxLength={80} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={field} />
        </label>
      )}
      <label className="block font-medium">Email
        <input type="email" required autoComplete="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} className={field} />
      </label>
      <label className="block font-medium">Password
        <input
          type="password"
          required
          autoComplete={mode === "login" ? "current-password" : "new-password"}
          minLength={mode === "signup" ? 10 : undefined}
          value={form.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })}
          className={field}
        />
        {mode === "signup" && <span className="mt-1 block text-xs text-[rgba(5,5,5,0.68)]">At least 10 characters.</span>}
      </label>

      {server === "waking" && (
        <p role="status" className="rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-xs">The server is waking up. This can take up to a minute; you can fill in the form now.</p>
      )}
      <p role="alert" aria-live="polite" className="min-h-5 text-xs font-semibold text-[#9b1c7f]">{error}</p>

      <button type="submit" disabled={busy} className="btn-primary w-full justify-center disabled:opacity-60">
        {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
      </button>

      <p className="text-xs text-[rgba(5,5,5,0.68)]">
        Prototype-grade login: passwords are stored hashed and sessions last 24 hours, but there is no password reset, email verification or
        multi-factor authentication. Use a password you do not use anywhere else, and do not enter real or confidential data in the workbench.
      </p>
    </form>
  );
}
