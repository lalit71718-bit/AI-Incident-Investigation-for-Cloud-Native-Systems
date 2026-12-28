"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { makeApi } from "@/lib/api";
import { coverage, type SetupState } from "@/lib/setupSteps";

/** Says on every page what AEGIS cannot see yet. Nothing is shown when the monitoring is complete or the answer fails. */
export function SetupHint({ orgId }: { orgId: string }) {
  const [s, setS] = useState<SetupState | null>(null);
  useEffect(() => {
    let on = true;
    makeApi(orgId).get("/api/setup").then((d) => { if (on) setS(d as SetupState); }, () => { /* only a hint */ });
    return () => { on = false; };
  }, [orgId]);
  if (!s) return null;
  const c = coverage(s);
  if (c.level === "full") return null;
  return (
    <div role="status" className="border-b border-ui-line bg-ui-hover">
      <p className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-x-3 gap-y-0.5 px-4 py-2 text-[13px] md:px-7">
        <span>{c.level !== "none" && <b>{c.level === "learning" ? "Almost ready. " : "Limited monitoring. "}</b>}{c.text}</span>
        <Link href="/start" className="inline-flex min-h-6 items-center font-bold underline">{s.canManage ? "Continue the set-up" : "See the set-up"}</Link>
      </p>
    </div>
  );
}
