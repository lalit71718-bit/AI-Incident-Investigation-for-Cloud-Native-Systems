"use client";

import { useState } from "react";

export function LogoutButton() {
  const [busy, setBusy] = useState(false);
  async function logout() {
    setBusy(true);
    try {
      await fetch("/api/auth/logout", { method: "POST" });
    } finally {
      window.location.assign("/login");
    }
  }
  return (
    <button type="button" onClick={logout} disabled={busy} className="btn-secondary !px-4 !py-2 text-[13px] disabled:opacity-60">
      {busy ? "Signing out…" : "Sign out"}
    </button>
  );
}
