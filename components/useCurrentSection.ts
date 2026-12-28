"use client";

import { useEffect, useState } from "react";

/** The section that a reader is looking at: the last one whose top has passed the upper third of the window. Only for the marks in a navigation. */
export function useCurrentSection(ids: string[]): string {
  const key = ids.join(" ");
  const [current, setCurrent] = useState(ids[0] ?? "");
  useEffect(() => {
    let frame = 0;
    const look = () => {
      frame = 0;
      const line = window.innerHeight / 3;
      const all = key.split(" ").map((id) => document.getElementById(id)).filter((e) => e !== null)
        .map((e) => ({ id: e.id, top: (getComputedStyle(e).position === "sticky" ? e.parentElement ?? e : e).getBoundingClientRect().top }));
      const end = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4;
      const last = end ? all.at(-1) : all.filter((s) => s.top <= line).at(-1) ?? all[0];
      const row = last ? all.filter((s) => Math.abs(s.top - last.top) < 8) : []; // two sections side by side: the one that was asked for, or the first
      setCurrent((row.find((s) => `#${s.id}` === window.location.hash) ?? row[0])?.id ?? "");
    };
    const later = () => { if (!frame) frame = requestAnimationFrame(look); };
    later();
    window.addEventListener("scroll", later, { passive: true });
    window.addEventListener("resize", later);
    return () => { cancelAnimationFrame(frame); window.removeEventListener("scroll", later); window.removeEventListener("resize", later); };
  }, [key]);
  useEffect(() => { // on a phone the navigation is a row that scrolls: keep the mark inside it
    const mark = document.querySelector<HTMLElement>('nav[aria-label="Sections"] [aria-current="location"]'), row = mark?.parentElement;
    if (mark && row && row.scrollWidth > row.clientWidth) row.scrollTo({ left: mark.offsetLeft - (row.clientWidth - mark.offsetWidth) / 2 });
  }, [current]);
  return current;
}
