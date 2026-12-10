import Link from "next/link";
import { Logo } from "./Logo";

const links = [
  { href: "/#overview", label: "Overview" },
  { href: "/#architecture", label: "Architecture" },
  { href: "/#evaluation", label: "Evaluation" },
  { href: "/#safety", label: "Safety" },
];

export function Navbar() {
  return (
    <header
      className="fixed inset-x-0 top-0 z-50 border-b border-[rgba(5,5,5,0.08)] bg-[rgba(236,232,220,0.85)]"
      style={{ backdropFilter: "blur(16px)", WebkitBackdropFilter: "blur(16px)" }}
    >
      <div className="mx-auto flex h-16 max-w-[1500px] items-center justify-between px-5 md:px-10">
        <Link href="/#top" aria-label="AEGIS home" className="flex items-center">
          <Logo />
        </Link>
        <nav aria-label="Primary" className="hidden gap-9 text-sm font-medium text-ink md:flex">
          {links.map((l) => (
            <a key={l.href} href={l.href} className="opacity-75 transition hover:text-orchid hover:opacity-100">
              {l.label}
            </a>
          ))}
        </nav>
        <Link
          href="/dashboard"
          className="font-mono-ui rounded-full bg-orchid px-5 py-2.5 text-[11px] font-bold tracking-[0.12em] text-ink transition hover:scale-[1.04] hover:shadow-[0_0_0_6px_var(--accent-orchid-soft)]"
        >
          LAUNCH WORKBENCH ↗
        </Link>
      </div>
    </header>
  );
}
