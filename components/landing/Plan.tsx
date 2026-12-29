const STEPS = [
  ["Your systems report", "Your app sends messages, numbers and request paths. AEGIS opens your website every minute, and GitHub tells it what was changed and when."],
  ["AEGIS looks for the start", "It notices the trouble, follows the failed calls to the service that failed first, and saves the proof. Fixed rules do this, so the same data always gives the same answer."],
  ["Your team hears about it", "One message in Slack and by email, with the likely cause."],
  ["An AI agent gives a second opinion", "Gemini reads the same data, for test data only. It cannot change anything."],
  ["A person decides", "Nobody else can confirm the cause or approve a repair."],
  ["The repair goes your way", "It runs through the Git and pipeline that you already have. New data then shows if it works again. So far this works only in our own test shop."],
] as const;

const Tip = ({ x, y, turn = 0 }: { x: number; y: number; turn?: number }) => <path d="M0 0L-10 -5V5Z" transform={`translate(${x} ${y}) rotate(${turn})`} className="tip" />;
const Lines = ({ x, y, rows }: { x: number; y: number; rows: string[] }) => <>{rows.map((r, i) => <text key={r} x={x} y={y + i * 20}>{r}</text>)}</>;

/** The way of an incident through the system, drawn as a plan. On a small screen the same six points are a list. */
export function Plan() {
  return (
    <section id="how" className="surface-alabaster scroll-mt-16 border-y border-[rgba(5,5,5,0.1)] px-5 py-16 md:px-10 md:py-24">
      <div className="mx-auto max-w-[1340px]">
        <div className="flex flex-wrap items-end justify-between gap-x-14 gap-y-4">
          <h2 className="font-display max-w-[19ch] text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">It works beside the tools you already have</h2>
          <p className="max-w-[31rem] text-[1.02rem] leading-relaxed text-[rgba(5,5,5,0.72)]">AEGIS reads what your systems already report. There is one gate between its answer and your system, and only a person can open it.</p>
        </div>

        <svg viewBox="0 0 1300 520" className="plan mt-12 hidden w-full xl:block" aria-hidden="true">
          {/* what comes in */}
          <path d="M250 155H330Q346 155 346 171V229Q346 245 362 245H410M250 245H410M250 335H330Q346 335 346 319V261Q346 245 362 245" className="wire" /><Tip x={418} y={245} />
          {[["Your app", "messages, numbers, paths", 155], ["Your website", "opened every minute", 245], ["GitHub", "what was changed, and when", 335]].map(([name, text, y]) => (
            <g key={name}><rect x="1" y={Number(y) - 35} width="249" height="70" rx="6" className="box" /><text x="18" y={Number(y) - 5} className="name">{name}</text><text x="18" y={Number(y) + 18}>{text}</text></g>
          ))}
          {/* AEGIS */}
          <rect x="420" y="120" width="330" height="250" rx="8" fill="#ebe8e0" stroke="#050505" strokeWidth="2" />
          {[["Notices the trouble", "never after a single bad check", 168], ["Follows it to the start", "from service to service", 248], ["Saves the proof", "with a checksum", 328]].map(([name, text, y], i) => (
            <g key={name}>
              {i > 0 && <path d={`M444 ${Number(y) - 41}H726`} stroke="rgba(5,5,5,.22)" />}
              <text x="444" y={Number(y)} className="name">{name}</text><text x="444" y={Number(y) + 22}>{text}</text>
            </g>
          ))}
          <g stroke="#e048c4" strokeWidth="2.2" fill="none" strokeLinecap="round"><path d="M688 172l8-12 8 12 8-22 8 22" /><path d="M690 262h12v-14h16" /><circle cx="718" cy="248" r="3" fill="#e048c4" /><path d="M694 326l8 8 16-18" /></g>
          {/* second opinion and messages */}
          <path d="M585 370V426" className="wire soft" /><Tip x={585} y={432} turn={90} />
          <rect x="420" y="434" width="330" height="76" rx="6" className="box" strokeDasharray="5 5" /><text x="444" y="465" className="name">AI agent, Gemini</text><text x="444" y="488">a second opinion, for test data only</text>
          <path d="M700 370V386Q700 402 716 402H838Q854 402 854 418V472H1032" className="wire soft" /><Tip x={1038} y={472} />
          <rect x="1040" y="434" width="259" height="76" rx="6" className="box" /><text x="1060" y="465" className="name">Slack and email</text><text x="1060" y="488">your team knows at once</text>
          {/* the gate */}
          <path d="M750 245H818" className="wire" /><Tip x={826} y={245} />
          <path d="M905 165L985 245L905 325L825 245Z" fill="#e048c4" /><text x="905" y="241" textAnchor="middle" className="name">A person</text><text x="905" y="263" textAnchor="middle" className="name">decides</text>
          <text x="905" y="352" textAnchor="middle">without a yes, nothing moves</text>
          <path d="M985 245H1030" className="wire" /><Tip x={1038} y={245} />
          <rect x="1040" y="178" width="259" height="134" rx="6" className="box" /><text x="1060" y="212" className="name">Repair</text><Lines x={1060} y={238} rows={["through your own Git and", "pipeline; so far only in our", "own test shop"]} />
          {/* back to the app */}
          <path d="M1170 178V66Q1170 50 1154 50H141Q125 50 125 66V110" className="wire" /><Tip x={125} y={118} turn={90} />
          <rect x="455" y="32" width="390" height="36" fill="#fbfaf6" /><text x="650" y="55" textAnchor="middle">the corrected version goes live, and new data proves it</text>
        </svg>

        <ol className="mt-10 max-w-3xl border-l-2 border-[#050505] pl-6 xl:sr-only">
          {STEPS.map(([name, text]) => (
            <li key={name} className="relative pb-7 last:pb-0">
              <span aria-hidden="true" className={`absolute -left-[1.98rem] top-1.5 h-3.5 w-3.5 ${name === "A person decides" ? "rotate-45 bg-[#e048c4]" : "bg-[#050505]"}`} />
              <h3 className="font-display text-xl leading-snug">{name}</h3>
              <p className="mt-1 text-[15px] leading-relaxed text-[rgba(5,5,5,0.72)]">{text}</p>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
