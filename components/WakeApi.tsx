"use client";

import { useEffect } from "react";

// The free API sleeps when nobody uses it. Waking it while the visitor reads the landing page hides most of that delay.
export function WakeApi() {
  useEffect(() => {
    fetch("/api/auth/me").catch(() => {});
  }, []);
  return null;
}
