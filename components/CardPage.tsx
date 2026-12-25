import Link from "next/link";
import { Logo } from "./Logo";

export function CardPage({ badge, title, intro, children }: { badge: string; title: string; intro?: string; children: React.ReactNode }) {
  return (
    <main className="surface-cream flex min-h-screen items-center justify-center px-5 py-12 text-[#050505]">
      <div className="w-full max-w-md">
        <Link href="/" aria-label="Back to the AEGIS landing page" className="mb-8 flex justify-center"><Logo className="h-9" /></Link>
        <div className="panel p-7 shadow-[0_30px_80px_-40px_rgba(5,5,5,0.35)]">
          <span className="badge badge-ink">{badge}</span>
          <h1 className="font-display mt-3 text-3xl">{title}</h1>
          {intro && <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">{intro}</p>}
          <div className="mt-6">{children}</div>
        </div>
      </div>
    </main>
  );
}
