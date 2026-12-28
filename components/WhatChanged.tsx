"use client";

import { offset, utc, type Release } from "@/lib/workbenchView";
import { Diff } from "./Diff";
import { Cite } from "./SavedEvidence";
import { Card, Pill } from "./workbench/ui";

const distance = (o: string) => `${o.slice(1)} ${o[0] === "+" ? "after" : "before"}`;

/** The new versions that went live before and during the incident, as the pipeline told AEGIS. They are no part of the points. */
export function WhatChanged({ releases, start }: { releases: Release[]; start: string }) {
  if (!releases.length) return null;
  return (
    <Card title="What changed just before" note="New versions that went live around the incident. The pipeline said this, AEGIS did not measure it, and it gives no points to any cause." aria-label="What changed" data-testid="what-changed">
      <ul className="space-y-6">{[...releases].reverse().slice(0, 5).map((r) => (
        <li key={r.id} className="grid min-w-0 gap-x-8 gap-y-3 border-t border-ui-line pt-5 first:border-0 first:pt-0 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
          <div className="min-w-0">
            <p className="break-words text-[17px] font-semibold leading-snug">{r.service}: version {r.version || "not known"} {r.takesBack && <Pill tone="good">Takes a change back</Pill>}</p>
            {r.title && <p className="mt-1.5 break-words text-[15px] leading-relaxed">{r.title}</p>}
            <dl className="mt-3 grid gap-y-1.5 text-[15px] sm:grid-cols-[7.5rem_minmax(0,1fr)] [&_dt]:text-ui-ink2">
              <dt>Went live</dt><dd>{utc(r.at)}, {distance(offset(r.at, start))} the reported start</dd>
              {r.previousVersion && <><dt>Before it</dt><dd>Version {r.previousVersion}</dd></>}
              {r.commit && <><dt>Commit</dt><dd className="font-mono-ui text-sm">{r.commit.slice(0, 7)}</dd></>}
              <dt>Evidence</dt><dd><Cite ids={[r.id]} /></dd>
            </dl>
          </div>
          {r.diff && <details open className="min-w-0"><summary className="w-fit cursor-pointer text-[15px] font-semibold">Changed lines</summary><Diff text={r.diff} /></details>}
        </li>
      ))}</ul>
      {releases.length > 5 && <p className="mt-4 text-sm text-ui-ink2">{releases.length - 5} earlier ones are in the saved evidence.</p>}
    </Card>
  );
}
