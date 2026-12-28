"use client";

import { useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import { utc } from "@/lib/workbenchView";
import { Card, Pill } from "./workbench/ui";

type Change = { repo: string; sha: string; at: string; author: string; message: string; commits: number; files: string[]; filesAll: number; url: string | null; services: string[]; suspect: boolean; after: boolean; minutes: number };
const span = (m: number) => (m < 1 ? "less than a minute" : m < 90 ? `${m} minute${m === 1 ? "" : "s"}` : `${Math.round(m / 60)} hours`);

/** Changes of the code around the beginning of an incident. A hint next to the investigation; it changes no result. */
export function CodeChanges({ api, id, tick }: { api: ReturnType<typeof makeApi>; id: string; tick: string }) {
  const [data, setData] = useState<{ changes: Change[]; connected: boolean } | null>(null);
  useEffect(() => {
    let here = true;
    api.get(`/api/incidents/${encodeURIComponent(id)}/changes`).then((d) => { if (here) setData(d); }, () => { if (here) setData(null); });
    return () => { here = false; };
  }, [api, id, tick]);
  if (!data?.connected) return null;
  return (
    <Card title="Code changes around the beginning" note="From GitHub. A change shortly before a fault is a hint, not a proof. The investigation does not use it.">
      {!data.changes.length ? <p className="text-[15px] text-ui-ink2">No change was reported in the 24 hours before.</p> : (
        <ul className="text-[15px] leading-relaxed">
          {data.changes.map((c) => (
            <li key={`${c.repo} ${c.sha}`} className="grid gap-x-6 gap-y-1 break-words border-t border-ui-line py-4 first:border-0 first:pt-0 md:grid-cols-[13rem_minmax(0,1fr)]">
              <span><b className="block">{span(c.minutes)} {c.after ? "after it began" : "before it began"}</b>{c.suspect && !c.after && <Pill tone="warn">Look at this one</Pill>}</span>
              <span className="min-w-0"><b>{c.message || "(no text)"}</b>{c.services.length > 0 && <span className="block">Touches {c.services.join(", ")}</span>}
                <span className="block text-sm text-ui-ink2">{c.repo}, {c.url ? <a href={c.url} target="_blank" rel="noreferrer" className="underline">{c.sha.slice(0, 7)}</a> : c.sha.slice(0, 7)}, {c.author}, {utc(c.at)}, {c.filesAll} file{c.filesAll === 1 ? "" : "s"}</span>
                {c.files.length > 0 && <details className="text-sm"><summary className="w-fit cursor-pointer font-semibold">Files</summary><ul className="mt-1 list-disc pl-5">{c.files.map((f) => <li key={f} className="break-all">{f}</li>)}</ul>{c.filesAll > c.files.length && <p>and {c.filesAll - c.files.length} more</p>}</details>}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
