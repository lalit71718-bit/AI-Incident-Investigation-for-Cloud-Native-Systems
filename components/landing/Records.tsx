"use client";

import { useRef, useState, type KeyboardEvent } from "react";

// One order of the recorded run: a pen, 28 December 2026, 22:30:14. Start and length of every step in milliseconds.
const PATH = [
  { name: "api-gateway", from: 0, long: 19.3, code: "502", depth: 0 }, { name: "order-service", from: 3, long: 14, code: "502", depth: 1 },
  { name: "inventory-service", from: 6, long: 3.3, code: "200", depth: 2 }, { name: "payment-service", from: 11, long: 4.1, code: "500", depth: 2 },
];
const DIFF = [[" ", 'if kind == "cod":'], [" ", '    return {"status": "to pay", …}'], ["+", 'bank = method.split(":")[1].upper()'], ["+", 'return {…, "receipt": f"… by {kind}, {bank} Bank"}']] as const;

const SAYS = [
  { id: "path", says: "Every failed order starts to fail in payment-service.", kind: "The path of one order for a pen" },
  { id: "log", says: "The program stops when somebody pays with UPI.", kind: "The message in its log, 59 times" },
  { id: "code", says: "One line of new code went live just before.", kind: "The change, from GitHub and the pipeline" },
] as const;

function Path() {
  return (
    <div>
      <ul className="space-y-1">
        {PATH.map((s) => {
          const start = s.code === "500", fine = s.code === "200";
          return (
            <li key={s.name} className="grid grid-cols-[minmax(0,10.5rem)_minmax(0,1fr)_2.4rem] items-center gap-3 max-sm:grid-cols-[minmax(0,8.6rem)_minmax(0,1fr)_2rem]">
              <span className="font-mono-ui truncate text-[13.5px] text-[#050505] max-sm:text-[12px]" style={{ paddingLeft: `${s.depth * 0.8}rem` }}>{s.name}</span>
              <span className="relative block h-9 border-l border-[rgba(5,5,5,0.3)] bg-[repeating-linear-gradient(90deg,transparent_0_calc(25%-1px),rgba(5,5,5,.09)_calc(25%-1px)_25%)]">
                <span className={`absolute inset-y-1.5 ${start ? "bg-[#e048c4]" : fine ? "bg-[rgba(5,5,5,0.32)]" : "border border-[rgba(5,5,5,0.55)] bg-[rgba(5,5,5,0.06)]"}`} style={{ left: `${(s.from / 20) * 100}%`, width: `${(s.long / 20) * 100}%` }} />
              </span>
              <span className={`figure font-mono-ui text-right text-[13px] ${start ? "font-bold text-[#9b1580]" : "text-[rgba(5,5,5,0.7)]"}`}>{s.code}</span>
            </li>
          );
        })}
      </ul>
      <div aria-hidden="true" className="figure ml-[11.25rem] mr-[3.15rem] mt-1.5 flex justify-between text-xs text-[rgba(5,5,5,0.7)] max-sm:ml-[9.35rem] max-sm:mr-[2.75rem]"><span>0</span><span>10</span><span>20 ms</span></div>
      <p className="mt-5 max-w-[54ch] text-[15px] leading-relaxed text-[rgba(5,5,5,0.7)]">The gateway and the order service answer 502: they only repeat what they got. The payment answers 500 by itself. The stock did its work.</p>
    </div>
  );
}
const Log = () => (
  <div className="font-mono-ui text-[13.5px] leading-[1.9] text-[rgba(5,5,5,0.7)] max-sm:text-[12px]">
    <p>22:29:30.355  INFO      payment-service started</p>
    <p className="-mx-3 bg-[rgba(224,72,196,0.14)] px-3 text-[#050505]"><span className="text-[#9b1580]">22:29:31.430  CRITICAL</span>  payment failed for method upi: IndexError: list index out of range</p>
    <p className="-mx-3 bg-[rgba(224,72,196,0.14)] px-3 text-[#050505]"><span className="text-[#9b1580]">22:29:32.479  CRITICAL</span>  payment failed for method upi: IndexError: list index out of range</p>
    <p>22:29:33.048  WARNING   payment declined</p>
    <p className="font-sans mt-5 max-w-[54ch] text-[15px] leading-relaxed text-[rgba(5,5,5,0.7)]">The service started again at 22:29:30. The first UPI payment failed one second later.</p>
  </div>
);
const Code = () => (
  <div>
    <p className="font-mono-ui text-[13px] text-[rgba(5,5,5,0.7)]">payment.py, version 1.1.0: Print the bank name on the receipt</p>
    <pre tabIndex={0} aria-label="The changed lines" className="font-mono-ui mt-3 overflow-x-auto text-[13.5px] leading-[1.9] max-sm:text-[12px]">{DIFF.map(([sign, text]) => <span key={text} className={`block whitespace-pre px-3 ${sign === "+" ? "bg-[rgba(224,72,196,0.14)] text-[#050505]" : "text-[rgba(5,5,5,0.7)]"}`}><span className="text-[#9b1580]">{sign}</span> {text}</span>)}</pre>
    <p className="mt-5 max-w-[54ch] text-[15px] leading-relaxed text-[rgba(5,5,5,0.7)]">&ldquo;card:hdfc&rdquo; has a bank after the colon. &ldquo;upi&rdquo; has none, so the program stops. AEGIS calls this a strong hint, not a proof: the repair shows if it was the reason.</p>
  </div>
);

/** What AEGIS says on the left, the saved record behind it on the right. The three belong to the incident at the top of the page. */
export function Records() {
  const [open, setOpen] = useState<(typeof SAYS)[number]["id"]>("path");
  const tabs = useRef<HTMLDivElement>(null), now = SAYS.find((s) => s.id === open)!;
  const keys = (e: KeyboardEvent) => {
    const step = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const to = (SAYS.findIndex((s) => s.id === open) + step + SAYS.length) % SAYS.length;
    setOpen(SAYS[to].id); tabs.current?.querySelectorAll("button")[to]?.focus();
  };
  return (
    <section id="proof" className="surface-cream scroll-mt-16 px-5 py-16 md:px-10 md:py-24">
      <div className="mx-auto max-w-[1340px]">
        <h2 className="font-display max-w-[24ch] text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">Behind every sentence is the record it comes from</h2>
        <div className="mt-10 grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.45fr)]">
          <div ref={tabs} role="tablist" aria-label="What AEGIS says about this incident" aria-orientation="vertical" onKeyDown={keys} className="border-t border-[rgba(5,5,5,0.2)]">
            {SAYS.map((s) => (
              <button key={s.id} id={`says-${s.id}`} type="button" role="tab" aria-selected={open === s.id} aria-controls="record" tabIndex={open === s.id ? 0 : -1} onClick={() => setOpen(s.id)}
                className={`font-display relative block w-full border-b border-[rgba(5,5,5,0.2)] py-6 pr-8 text-left text-[1.3rem] leading-snug transition-colors md:text-[1.45rem] lg:min-h-[7.6rem] ${open === s.id ? "text-[#050505]" : "text-[rgba(5,5,5,0.6)] hover:text-[#050505]"}`}>
                {s.says}
                {open === s.id && <span aria-hidden="true" className="absolute right-0 top-1/2 hidden h-0.5 w-6 bg-[#e048c4] lg:block" />}
              </button>
            ))}
          </div>
          <div id="record" role="tabpanel" aria-labelledby={`says-${open}`} className="min-w-0 rounded-[10px] border border-[rgba(5,5,5,0.2)] bg-[#fbfaf6] p-5 max-lg:mt-6 md:p-8 lg:min-h-[23rem]">
            <p className="mb-6 text-sm text-[rgba(5,5,5,0.7)]">{now.kind}</p>
            {open === "path" ? <Path /> : open === "log" ? <Log /> : <Code />}
          </div>
        </div>
        <p className="mt-6 max-w-[80ch] text-[1.02rem] leading-relaxed text-[rgba(5,5,5,0.72)]">If data is missing, AEGIS says that it is missing. If the data does not point to one service, it names no cause and says what would help.</p>
      </div>
    </section>
  );
}
