import Link from "next/link";
import { StillShop } from "./landing/StillShop";
import { Logo } from "./Logo";

/** The pages with one form: the form, and on a wide screen the example shop beside it. */
export function AuthFrame({ title, intro, badge, children, foot }: { title: string; intro?: string; badge?: string; children: React.ReactNode; foot?: React.ReactNode }) {
  return (
    <main className="surface-cream grid min-h-screen text-[#050505] lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
      <div className="flex items-center justify-center bg-[#fbfaf6] px-5 py-10 lg:border-r lg:border-[rgba(5,5,5,0.12)]">
        <div className="w-full max-w-md">
          <Link href="/" aria-label="Back to the AEGIS landing page" className="mb-10 inline-flex"><Logo className="h-9" /></Link>
          {badge && <p className="mb-1.5 text-sm font-semibold text-[rgba(5,5,5,0.68)]">{badge}</p>}
          <h1 className="font-display text-[2rem] leading-[1.1] sm:text-4xl">{title}</h1>
          {intro && <p className="mt-3 text-[15px] leading-relaxed text-[rgba(5,5,5,0.72)]">{intro}</p>}
          <div className="mt-7">{children}</div>
          {foot}
        </div>
      </div>
      <div className="hidden min-w-0 flex-col justify-center gap-8 px-10 xl:px-16 lg:flex">
        <StillShop />
        <p className="mx-auto max-w-md text-center text-sm leading-relaxed text-[rgba(5,5,5,0.72)]"><b className="text-[#050505]">Example incident. Synthetic data.</b> Three services fail, but only one of them started it.</p>
      </div>
    </main>
  );
}
