import Link from "next/link";
import { Logo } from "./Logo";

const repoUrl = process.env.NEXT_PUBLIC_REPO_URL || "https://github.com/lalit71718-bit/AI-Incident-Investigation-for-Cloud-Native-Systems";

const limits = [
  "It is a prototype and not ready for real companies yet.",
  "It was tested only with our own test systems, not with data of real customers.",
  "It repairs only our own test shop, and only after a person has approved it.",
  "In our tests with real faults, 3 of 10 times the true cause was among its first three answers. We want to improve this.",
];

export function GovernanceFooter() {
  return (
    <>
      <section id="tests" data-nav-theme="light" className="surface-alabaster scroll-mt-16 border-t border-[rgba(5,5,5,0.1)] px-5 py-20 md:px-10 md:py-28">
        <div className="mx-auto grid max-w-[1340px] gap-x-16 gap-y-14 lg:grid-cols-2">
          <div>
            <h2 className="font-display text-balance text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">How we test it</h2>
            <p className="mt-6 max-w-lg text-[17px] leading-relaxed text-[rgba(5,5,5,0.72)]">We break a running test system on purpose. So we know the true cause, and compare it with the answer of AEGIS. Every result is on the dashboard, the wrong ones too.</p>
            <div className="mt-9 flex flex-wrap gap-4">
              <Link href="/dashboard#confidence" className="btn-primary text-sm">See the test results</Link>
              <a href={repoUrl} target="_blank" rel="noopener noreferrer" className="btn-secondary text-sm">GitHub repository</a>
            </div>
          </div>
          <div>
            <h2 className="font-display text-balance text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">What it cannot do yet</h2>
            <ul className="mt-6 space-y-3">
              {limits.map((b) => (
                <li key={b} className="flex gap-3 text-[17px] leading-snug">
                  <span aria-hidden="true" className="mt-2.5 h-0.5 w-4 shrink-0 bg-[#e048c4]" />
                  {b}
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <footer data-nav-theme="dark" className="bg-[#050505] px-5 py-12 text-[#ece8dc] md:px-10">
        <div className="mx-auto flex max-w-[1340px] flex-col gap-6 md:flex-row md:items-center md:justify-between">
          <Logo className="h-9" tone="cream" />
          <p className="text-sm leading-relaxed text-[#ece8dc]/65">Built for the NTT DATA challenge at CODERED&apos;26 by team 404BRAIN.</p>
        </div>
      </footer>
    </>
  );
}
