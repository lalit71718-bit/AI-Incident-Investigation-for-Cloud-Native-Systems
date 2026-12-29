"use client";

import { useEffect, useState } from "react";
import { safeNext } from "@/lib/next";

type Mode = "login" | "signup";

const after = () => safeNext(new URLSearchParams(window.location.search).get("next"));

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

  const field = "mt-1 w-full min-h-11 rounded-xl border border-[rgba(5,5,5,0.4)] bg-white px-3 py-2.5 outline-none focus:ring-2 focus:ring-[#e048c4]";

  return (
    <form onSubmit={submit} className="space-y-4 text-sm" noValidate>
      <div className="flex gap-1 rounded-2xl border border-[rgba(5,5,5,0.2)] p-1 text-sm font-semibold" role="tablist" aria-label="Sign in or create an account">
        {(["login", "signup"] as Mode[]).map((m) => (
          <button
            key={m}
            type="button"
            role="tab"
            aria-selected={mode === m}
            onClick={() => { setMode(m); setError(null); }}
            className={`min-h-11 flex-1 rounded-xl px-4 transition-colors ${mode === m ? "bg-[#f6dff0] text-[#050505]" : "text-[rgba(5,5,5,0.68)] hover:bg-[rgba(5,5,5,0.06)]"}`}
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
        <p role="status" className="rounded-xl bg-[#efece5] px-3 py-2 text-[13px]">The server is waking up. This can take up to a minute; you can fill in the form now.</p>
      )}
      <p role="alert" aria-live="polite" className="min-h-5 text-[13px] font-semibold text-[#9a2318]">{error}</p>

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
