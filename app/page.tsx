import Link from "next/link";
import { Hero } from "@/components/Hero";
import { Logo } from "@/components/Logo";
import { Navbar } from "@/components/Navbar";
import { WakeApi } from "@/components/WakeApi";

const REPO = process.env.NEXT_PUBLIC_REPO_URL || "https://github.com/lalit71718-bit/AI-Incident-Investigation-for-Cloud-Native-Systems";

const STEPS = [
  ["Connect", "Your app sends its messages, numbers and request paths to AEGIS. The set-up page guides you."],
  ["Notice", "Once a minute AEGIS compares every part with normal. When something breaks, your team gets an email and a Slack message."],
  ["Explain", "AEGIS names the part that is probably broken and shows the proof. An AI agent gives a second opinion."],
  ["Decide", "An engineer says yes or no. Nothing is repaired without the approval of a person."],
];

const FEATURES = [
  ["Checks from outside", "Opens your website every minute, as a customer does."],
  ["Checks from inside", "Looks for errors, slow answers, crashes, full memory and silence in each part."],
  ["Map of your services", "Shows who calls whom, so you see where the trouble started and where it spread."],
  ["Code changes", "Shows which GitHub change came just before the problem."],
  ["Proof for every answer", "Each sentence links to the saved line, number or request behind it."],
  ["A record of decisions", "Who saw it, who approved it and when. Each company sees only its own data."],
];

const RESULTS = [
  ["26 of 28", "Small test apps", "The AI agent named exactly the broken parts in 26 of 28 made-up faults."],
  ["3 of 10", "Large demo shop", "The right cause was in the first 3 answers. This was the older search, and it is far below our goal of 75%."],
  ["1 min 43 s", "Time to notice", "We broke the payment part of our test shop. AEGIS opened the incident after this time. Measured once."],
];

const LIMITS = [
  "AEGIS is a prototype. It is not ready for real companies yet.",
  "It names a likely cause. A person has to check it.",
  "It never repairs anything by itself. A real repair works only in our own test shop.",
  "Passwords and email addresses are hidden when AEGIS recognises them. It can miss some.",
  "It sees only what your app sends, and it can miss small problems.",
];

const title = "font-display text-2xl md:text-[34px] md:leading-tight";

export default function Home() {
  return (
    <>
      <WakeApi />
      <Navbar />
      <main>
        <Hero />

        <section id="how" className="px-5 py-16 md:px-8 md:py-20">
          <div className="mx-auto max-w-[1160px]">
            <h2 className={title}>How it works</h2>
            <ol className="mt-10 grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map(([name, text], i) => (
                <li key={name} className="border-t-2 border-accent pt-4">
                  <h3 className="text-lg font-semibold">{i + 1}. {name}</h3>
                  <p className="mt-2 text-[15px] leading-relaxed text-ink-muted">{text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="features" className="border-y border-line bg-white px-5 py-16 md:px-8 md:py-20">
          <div className="mx-auto grid max-w-[1160px] gap-10 lg:grid-cols-[1fr_2fr]">
            <h2 className={title}>What you get</h2>
            <dl className="grid gap-x-10 gap-y-8 sm:grid-cols-2">
              {FEATURES.map(([name, text]) => (
                <div key={name}><dt className="font-semibold">{name}</dt><dd className="mt-1.5 text-[15px] leading-relaxed text-ink-muted">{text}</dd></div>
              ))}
            </dl>
          </div>
        </section>

        <section id="results" className="px-5 py-16 md:px-8 md:py-20">
          <div className="mx-auto max-w-[1160px]">
            <h2 className={title}>What we measured</h2>
            <p className="mt-3 max-w-2xl text-[17px] leading-relaxed text-ink-muted">We break a test app on purpose, so we know the true cause. Then we check the answer. We show the weak results too.</p>
            <dl className="mt-10 grid gap-8 md:grid-cols-3">
              {RESULTS.map(([n, name, text]) => (
                <div key={name} className="flex flex-col">
                  <dt className="font-semibold">{name}</dt>
                  <dd className="font-display -order-1 mb-2 text-4xl">{n}</dd>
                  <dd className="mt-1.5 text-[15px] leading-relaxed text-ink-muted">{text}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-8 text-sm"><a href={`${REPO}/blob/main/docs/EVALUATION.md`} target="_blank" rel="noopener noreferrer" className="font-semibold underline">Read how we tested</a></p>
          </div>
        </section>

        <section id="limits" className="border-t border-line bg-white px-5 py-16 md:px-8 md:py-20">
          <div className="mx-auto grid max-w-[1160px] gap-10 lg:grid-cols-[1fr_2fr]">
            <h2 className={title}>Safety and limits</h2>
            <ul className="divide-y divide-line text-[15px] leading-relaxed">
              {LIMITS.map((t) => <li key={t} className="py-3 first:pt-0">{t}</li>)}
            </ul>
          </div>
        </section>
      </main>

      <footer className="bg-ink px-5 py-10 text-white md:px-8">
        <div className="mx-auto flex max-w-[1160px] flex-wrap items-center justify-between gap-6">
          <div>
            <Logo tone="cream" />
            <p className="mt-3 text-sm text-white/75">Made by team 404BRAIN for the NTT DATA challenge at CODERED&apos;26.</p>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-7 gap-y-2 text-sm">
            <a href={REPO} target="_blank" rel="noopener noreferrer" className="py-1 underline-offset-4 hover:underline">Code on GitHub</a>
            <Link href="/dashboard" className="py-1 underline-offset-4 hover:underline">Open AEGIS</Link>
          </nav>
        </div>
      </footer>
    </>
  );
}
