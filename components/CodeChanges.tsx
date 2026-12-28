"use client";

import { useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import { utc } from "@/lib/workbenchView";

type Change = { repo: string; sha: string; at: string; author: string; message: string; commits: number; files: string[]; filesAll: number; url: string | null; services: string[]; suspect: boolean; after: boolean; minutes: number };
const muted = "text-[rgba(17,24,39,0.68)]";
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
    <>
      <h3 className="mt-5 text-sm font-bold">Code changes around the beginning</h3>
      {!data.changes.length ? <p className={`mt-1 text-sm ${muted}`}>No change was reported in the 24 hours before.</p> : (
        <ul className="mt-2 space-y-2 text-sm">
          {data.changes.map((c) => (
            <li key={`${c.repo} ${c.sha}`} className={`break-words rounded-lg border px-3 py-2 ${c.suspect && !c.after ? "border-[#a3197f]" : "border-[rgba(17,24,39,0.09)]"}`}>
              <b>{span(c.minutes)} {c.after ? "after it began" : "before it began"}</b>{c.services.length > 0 && <> · touches <b>{c.services.join(", ")}</b></>}<br />
              {c.message || "(no text)"}<br />
              <span className={`text-xs ${muted}`}>{c.repo} · {c.url ? <a href={c.url} target="_blank" rel="noreferrer" className="underline">{c.sha.slice(0, 7)}</a> : c.sha.slice(0, 7)} · {c.author} · {utc(c.at)} · {c.filesAll} file{c.filesAll === 1 ? "" : "s"}</span>
              {c.files.length > 0 && <details className="text-xs"><summary className="cursor-pointer underline">Files</summary><ul className="mt-1 list-disc pl-5">{c.files.map((f) => <li key={f} className="break-all">{f}</li>)}</ul>{c.filesAll > c.files.length && <p>and {c.filesAll - c.files.length} more</p>}</details>}
            </li>
          ))}
        </ul>
      )}
      <p className={`mt-2 text-xs ${muted}`}>A change shortly before a fault is a hint, not a proof. The investigation does not use it.</p>
    </>
  );
}
