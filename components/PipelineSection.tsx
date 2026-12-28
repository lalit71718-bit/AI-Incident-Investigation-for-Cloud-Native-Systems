import Link from "next/link";

const steps = [
  ["An alert arrives", "AEGIS opens one incident and tells your team."],
  ["AEGIS reads the data", "It takes the messages, numbers and request paths of that time. Known secrets are hidden first."],
  ["It finds where the failure started", "It follows the failed calls from service to service. An AI agent gives a second opinion."],
  ["It shows the proof", "Every sentence links to the saved data behind it."],
  ["A person decides", "A person confirms the cause and approves the repair. New data then shows if it works again."],
];

export function PipelineSection() {
  return (
    <section id="how" data-nav-theme="light" className="surface-cream scroll-mt-16 px-5 py-20 md:px-10 md:py-28">
      <div className="mx-auto grid max-w-[1340px] items-start gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <div>
          <h2 className="font-display max-w-xl text-balance text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">Five steps, and the last one belongs to a person</h2>
          <Link href="/dashboard" className="btn-primary mt-8 text-sm">Open platform</Link>
        </div>
        <ol className="border-t border-[rgba(5,5,5,0.16)]">
          {steps.map(([name, text], i) => (
            <li key={name} className="grid grid-cols-[2rem_minmax(0,1fr)] gap-x-5 border-b border-[rgba(5,5,5,0.16)] py-5">
              <span aria-hidden="true" className="grid h-8 w-8 place-items-center rounded-lg bg-[#050505] text-sm font-bold text-[#fbfaf6]">{i + 1}</span>
              <div>
                <h3 className="font-display text-xl leading-snug">{name}</h3>
                <p className="mt-1 text-[15px] leading-relaxed text-[rgba(5,5,5,0.72)]">{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
