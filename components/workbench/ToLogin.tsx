"use client";

import { useEffect } from "react";
import { PageLoading } from "../PageLoading";

/** To the sign-in page, and from there back to the incident of the link. */
export function ToLogin() {
  useEffect(() => {
    const incident = new URLSearchParams(window.location.search).get("incident");
    window.location.replace(incident ? `/login?next=${encodeURIComponent(`/workbench?incident=${incident}`)}` : "/login");
  }, []);
  return <PageLoading what="the sign-in page" />;
}
