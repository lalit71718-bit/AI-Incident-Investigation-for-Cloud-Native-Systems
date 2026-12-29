import Link from "next/link";
import { Logo } from "./Logo";

const repoUrl = process.env.NEXT_PUBLIC_REPO_URL || "https://github.com/lalit71718-bit/AI-Incident-Investigation-for-Cloud-Native-Systems";

// docs/results/platform-test.md, 29 December 2026. The right answers were saved in Git before the run.
type Result = "right" | "open" | "wrong" | "missed";
const TEST: { name: string; with: string; faults: [string, Result][] }[] = [
  { name: "FraudScope", with: "Node.js, MongoDB", faults: [["Database down", "right"], ["Database slow", "right"], ["Backend stops", "open"], ["Sign-in key changed", "missed"]] },
  { name: "Food orders", with: "Python, PostgreSQL", faults: [["Bug in the payment", "right"], ["Card bank slow", "right"], ["Database down", "wrong"], ["2 of 100 payments fail", "missed"]] },
  { name: "Train tickets", with: "Node.js, Java, Python", faults: [["Booking slow", "right"], ["Mail fails", "right"], ["Booking stops", "wrong"]] },
];
const HATCH = "bg-[repeating-linear-gradient(115deg,transparent_0_6px,rgba(5,5,5,.13)_6px_7px)] outline outline-1 -outline-offset-1 outline-[#050505]";
const LOOK: Record<Result, { box: string; word: string }> = {
  right: { box: "bg-[#f6dff0] outline outline-1 -outline-offset-1 outline-[#e048c4]", word: "✓ Right cause" },
  open: { box: HATCH, word: "Right service, cause left open" },
  wrong: { box: HATCH, word: "Noticed, but the wrong part named" },
  missed: { box: "outline-dashed outline-1 -outline-offset-1 outline-[rgba(5,5,5,0.6)]", word: "Missed" },
};

const limits = [
  "It is a prototype and not ready for real companies yet.",
  "It was tested only with our own test systems, not with data of real customers.",
  "It repairs only our own test shop, and only after a person has approved it.",
  "In an older test, Gemini searched without our fixed rules. The true cause was among its first three answers for 3 of 10 faults.",
];

export function GovernanceFooter() {
  return (
    <>
      <section id="tests" className="surface-alabaster scroll-mt-16 border-t border-[rgba(5,5,5,0.1)] px-5 py-16 md:px-10 md:py-24">
        <div className="mx-auto max-w-[1340px]">
          <div className="flex flex-wrap items-end justify-between gap-x-14 gap-y-4">
            <h2 className="font-display max-w-[22ch] text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">We broke three platforms in 11 ways. Here is every answer.</h2>
            <p className="max-w-[31rem] text-[1.02rem] leading-relaxed text-[rgba(5,5,5,0.72)]">AEGIS noticed 9 of 11 faults and named the right cause for 6. Four healthy copies ran at the same time, and it raised no false alarm.</p>
          </div>

          <div className="mt-10 border-t border-[rgba(5,5,5,0.2)]">
            {TEST.map((p) => (
              <div key={p.name} className="grid gap-x-8 gap-y-3 border-b border-[rgba(5,5,5,0.2)] py-4 lg:grid-cols-[12rem_minmax(0,1fr)]">
                <div className="self-center"><h3 className="font-display text-lg leading-snug">{p.name}</h3><p className="text-sm text-[rgba(5,5,5,0.68)]">{p.with}</p></div>
                <ul className="grid grid-cols-2 gap-1.5 md:grid-cols-4">
                  {p.faults.map(([what, r]) => <li key={what} className={`flex min-h-[4.9rem] flex-col justify-between p-3 text-[15px] font-semibold leading-snug ${LOOK[r].box}`}>{what}<span className="mt-1.5 text-[13px] font-normal opacity-80">{LOOK[r].word}</span></li>)}
                </ul>
              </div>
            ))}
          </div>
          <p className="mt-4 text-sm text-[rgba(5,5,5,0.68)]">One run on 29 December 2026, with small platforms on one computer. The right answers were saved before it started. <a href={`${repoUrl}/blob/main/docs/results/platform-test.md`} target="_blank" rel="noopener noreferrer" className="font-semibold text-[#050505] underline underline-offset-4">Read the full result</a></p>

          <div className="mt-16 grid gap-x-16 gap-y-8 lg:grid-cols-[12rem_minmax(0,1fr)] lg:gap-x-8">
            <h2 className="font-display text-[1.6rem] leading-[1.1]">What it cannot do yet</h2>
            <ul className="grid gap-x-12 gap-y-5 md:grid-cols-2">
              {limits.map((b) => <li key={b} className="border-t border-[rgba(5,5,5,0.2)] pt-3 text-[16px] leading-relaxed">{b}</li>)}
            </ul>
          </div>
          <div className="mt-12 flex flex-wrap gap-3">
            <Link href="/dashboard" className="btn-primary">Open platform</Link>
            <a href={repoUrl} target="_blank" rel="noopener noreferrer" className="btn-secondary">GitHub repository</a>
          </div>
        </div>
      </section>

      <footer className="surface-cream border-t border-[rgba(5,5,5,0.1)] px-5 py-10 md:px-10">
        <div className="mx-auto flex max-w-[1340px] flex-col items-start gap-6 md:flex-row md:items-center md:justify-between">
          <Logo className="h-9" />
          <p className="text-sm leading-relaxed text-[rgba(5,5,5,0.68)]">Built for the NTT DATA challenge at CODERED&apos;26 by team 404BRAIN.</p>
        </div>
      </footer>
    </>
  );
}
