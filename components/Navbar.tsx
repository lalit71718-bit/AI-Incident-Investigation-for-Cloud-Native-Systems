"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Logo } from "./Logo";

const links = [
  { href: "/#walkthrough", label: "Walkthrough" },
  { href: "/#overview", label: "Overview" },
  { href: "/#architecture", label: "Capabilities" },
  { href: "/#evaluation", label: "Evaluation" },
  { href: "/#safety", label: "Safety" },
];

export function Navbar() {
  const [open, setOpen] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); toggle.current?.focus(); } };
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [open]);

  return (
    <header className="fixed inset-x-0 top-0 z-50 border-b border-[rgba(5,5,5,0.1)] bg-[#fbfaf6]">
      <div className="mx-auto flex h-16 max-w-[1420px] items-center justify-between gap-4 px-5 md:px-10">
        <Link href="/#top" aria-label="AEGIS home" className="flex items-center"><Logo /></Link>
        <nav aria-label="Primary" className="hidden gap-1 text-sm font-semibold md:flex">
          {links.map((l) => <a key={l.href} href={l.href} className="rounded-lg px-3 py-2.5 text-[rgba(5,5,5,0.72)] transition-colors hover:bg-[rgba(5,5,5,0.06)] hover:text-[#050505]">{l.label}</a>)}
        </nav>
        <div className="flex items-center gap-2">
          <Link href="/dashboard" className="btn-ink whitespace-nowrap px-3 py-2.5 text-sm sm:px-4">Open platform</Link>
          <button ref={toggle} type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls="mobile-nav" className="btn-secondary px-3.5 py-2.5 text-sm md:hidden">{open ? "Close" : "Menu"}</button>
        </div>
      </div>
      {open && (
        <nav id="mobile-nav" aria-label="Primary, small screen" className="border-t border-[rgba(5,5,5,0.1)] bg-[#fbfaf6] px-5 py-2 md:hidden">
          {links.map((l) => <a key={l.href} href={l.href} onClick={() => setOpen(false)} className="block border-b border-[rgba(5,5,5,0.08)] py-3.5 text-base font-semibold last:border-0">{l.label}</a>)}
        </nav>
      )}
    </header>
  );
}
