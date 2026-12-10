"use client";

import { useEffect, useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

const SLATS = 12;

// Venetian-blind transition: cream slats close over the alabaster section as you scroll.
export function ShutterDivider() {
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    gsap.registerPlugin(ScrollTrigger);
    const el = root.current;
    if (!el) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const slats = el.querySelectorAll<HTMLElement>("[data-slat]");
    if (reduce) {
      gsap.set(slats, { scaleY: 1 });
      return;
    }
    const ctx = gsap.context(() => {
      gsap.fromTo(
        slats,
        { scaleY: 0 },
        {
          scaleY: 1,
          ease: "none",
          stagger: 0.06,
          scrollTrigger: { trigger: el, start: "top 85%", end: "bottom 35%", scrub: 0.6 },
        },
      );
    }, el);
    return () => ctx.revert();
  }, []);

  return (
    <div ref={root} aria-hidden="true" className="relative h-[42vh] min-h-[260px] bg-[#f7f5ee]" data-nav-theme="light">
      {Array.from({ length: SLATS }, (_, i) => (
        <div
          key={i}
          data-slat
          className="absolute inset-x-0 origin-top bg-[#ece8dc]"
          style={{ top: `${(i * 100) / SLATS}%`, height: `calc(${100 / SLATS}% + 1px)`, transform: "scaleY(0)" }}
        />
      ))}
    </div>
  );
}
