import Link from "next/link";
import { Logo } from "./Logo";

const links = [
  { href: "/#how", label: "How it works" },
  { href: "/#features", label: "What you get" },
  { href: "/#results", label: "Test results" },
  { href: "/#limits", label: "Safety and limits" },
];

export function Navbar() {
  return (
    <header className="sticky top-0 z-50 border-b border-line bg-white">
      <div className="mx-auto flex h-16 max-w-[1224px] items-center justify-between gap-4 px-5 md:px-8">
        <Link href="/" aria-label="AEGIS home" className="flex items-center"><Logo /></Link>
        <nav aria-label="Primary" className="hidden gap-7 text-sm font-medium text-ink-muted md:flex">
          {links.map((l) => <a key={l.href} href={l.href} className="py-1 transition-colors hover:text-ink">{l.label}</a>)}
        </nav>
        <Link href="/dashboard" className="btn-primary text-sm">Open AEGIS</Link>
      </div>
    </header>
  );
}
