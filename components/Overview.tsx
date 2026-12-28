import { Loupe, Padlock, Query } from "@lucasmarkes/hairline/react";

const rules = [
  ["Show the proof", Loupe, "A loupe over a ruled sheet", "Every sentence about an incident links to the exact log line, metric or trace behind it. A checksum shows that nobody changed it afterwards."],
  ["Say when it is not enough", Query, "A question mark", "Missing data is reported as missing. When the evidence does not point to one service, AEGIS says so and names what would help."],
  ["Let a person decide", Padlock, "A padlock", "A cause is a hypothesis until somebody confirms it. Nothing in a system changes without an approval by a person with the right role."],
] as const;

export function Overview() {
  return (
    <section id="overview" data-nav-theme="light" className="surface-alabaster scroll-mt-16 border-y border-[rgba(5,5,5,0.1)] px-5 py-20 md:px-10 md:py-28">
      <div className="mx-auto max-w-[1340px]">
        <div className="grid items-end gap-x-16 gap-y-6 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
          <h2 className="font-display text-balance text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">When one service breaks, every service in front of it reports errors too.</h2>
          <p className="max-w-xl text-[1.02rem] leading-relaxed text-[rgba(5,5,5,0.72)]">On-call engineers jump between dashboards, logs, traces and runbooks while the alerts keep coming. AEGIS answers one question first: which service started it, and what changed there? It works beside the monitoring, the Git repository and the pipeline that a team already has.</p>
        </div>
        <dl className="landing-figures mt-14 grid border-y border-[rgba(5,5,5,0.16)] md:grid-cols-3">
          {rules.map(([title, Figure, label, text]) => (
            <div key={title} className="border-[rgba(5,5,5,0.16)] py-7 max-md:[&:not(:first-child)]:border-t md:px-8 md:first:pl-0 md:last:pr-0 md:[&:not(:first-child)]:border-l">
              <dd className="mx-auto max-w-[17rem]"><Figure theme="light" intensity={0.7} aria-label={label} /></dd>
              <dt className="font-display mt-4 text-xl leading-snug">{title}</dt>
              <dd className="mt-2 text-[15px] leading-relaxed text-[rgba(5,5,5,0.72)]">{text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
