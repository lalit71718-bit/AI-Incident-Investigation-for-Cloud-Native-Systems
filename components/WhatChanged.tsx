"use client";

import { offset, utc, type Release } from "@/lib/workbenchView";
import { Diff } from "./Diff";
import { Cite } from "./SavedEvidence";

const muted = "text-[rgba(5,5,5,0.68)]";

/** The new versions that went live before and during the incident, as the pipeline told AEGIS. They are no part of the points. */
export function WhatChanged({ releases, start }: { releases: Release[]; start: string }) {
  if (!releases.length) return null;
  return (
    <section className="mt-3 min-w-0 rounded-2xl border border-[rgba(5,5,5,0.15)] p-4" aria-label="What changed" data-testid="what-changed">
      <h3 className="text-xs font-bold tracking-widest">WHAT CHANGED</h3>
      <p className={`mt-1 text-xs ${muted}`}>New versions that went live around the incident. The pipeline said this, AEGIS did not measure it, and it gives no points to any cause.</p>
      <ul className="mt-2 space-y-3 text-sm">{[...releases].reverse().slice(0, 5).map((r) => (
        <li key={r.id} className="min-w-0">
          <p className="break-words"><b>{r.service}: version {r.version || "not known"}</b>{r.previousVersion && ` (before: ${r.previousVersion})`}, {utc(r.at)}, {offset(r.at, start)} from the start of the incident. <Cite ids={[r.id]} /></p>
          {r.title && <p className="mt-1 break-words">{r.title}{r.commit && <span className={`font-mono-ui text-xs ${muted}`}> commit {r.commit.slice(0, 7)}</span>}</p>}
          {r.diff && <details className="mt-1"><summary className="cursor-pointer text-xs font-semibold">Changed lines</summary><Diff text={r.diff} /></details>}
        </li>
      ))}</ul>
      {releases.length > 5 && <p className={`mt-2 text-xs ${muted}`}>{releases.length - 5} earlier ones are in the saved evidence.</p>}
    </section>
  );
}
