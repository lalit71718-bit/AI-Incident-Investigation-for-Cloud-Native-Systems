import Link from "next/link";
import type { ReactNode } from "react";

// The few building blocks of every workbench page, so that a title, a table or a state looks the same everywhere.
export type Tone = "good" | "warn" | "bad" | "quiet";
const PILL: Record<Tone, string> = {
  good: "bg-[var(--color-success-muted)] text-[var(--color-on-success-muted)]", warn: "bg-[var(--color-warning-muted)] text-[var(--color-on-warning-muted)]",
  bad: "bg-[var(--color-error-muted)] text-[var(--color-on-error-muted)]", quiet: "bg-ui-well text-ui-ink",
};
const SIGN: Record<Tone, string> = { good: "✓", warn: "◌", bad: "!", quiet: "" };

/** A state in one or two words. The sign says the same as the colour. */
export const Pill = ({ tone = "quiet", sign, children, className = "" }: { tone?: Tone; sign?: string; children: ReactNode; className?: string }) => (
  <span className={`inline-flex max-w-full items-center gap-1.5 rounded-md px-2 py-0.5 text-[13px] font-semibold leading-5 ${PILL[tone]} ${className}`}>{(sign ?? SIGN[tone]) && <span aria-hidden="true">{sign ?? SIGN[tone]}</span>}<span className="min-w-0">{children}</span></span>
);

export function Card({ title, note, action, children, flush = false, className = "", ...rest }: { title?: ReactNode; note?: ReactNode; action?: ReactNode; children: ReactNode; flush?: boolean; className?: string; id?: string; "aria-label"?: string; "data-testid"?: string }) {
  return (
    <section {...rest} className={`panel min-w-0 ${className}`}>
      {title && (
        <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 px-5 pt-5 md:px-6">
          <div className="min-w-0"><h2 className="text-[17px] font-semibold leading-snug">{title}</h2>{note && <p className="mt-1 max-w-[72ch] text-sm leading-relaxed text-ui-ink2">{note}</p>}</div>
          {action}
        </header>
      )}
      <div className={flush ? `overflow-hidden ${title ? "mt-4 border-t border-ui-line" : ""}` : `px-5 pb-5 md:px-6 md:pb-6 ${title ? "pt-4" : "pt-5 md:pt-6"}`}>{children}</div>
    </section>
  );
}

/** A place without content says why it is empty and what a person can do. */
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="panel px-6 py-14 text-center">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children && <div className="mx-auto mt-2 max-w-[56ch] text-[15px] leading-relaxed text-ui-ink2">{children}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

/** One fact with its name above it. */
export const Fact = ({ name, children }: { name: ReactNode; children: ReactNode }) => <div className="min-w-0"><dt className="text-[13px] text-ui-ink2">{name}</dt><dd className="mt-0.5 break-words text-[15px] font-semibold leading-snug">{children}</dd></div>;

/** A few figures in one row. */
export function Figures({ rows }: { rows: { name: string; value: ReactNode; text?: ReactNode; tone?: Tone }[] }) {
  return (
    <dl className={`panel grid grid-cols-2 ${rows.length === 3 ? "lg:grid-cols-3 max-lg:[&>*:last-child]:col-span-2" : "lg:grid-cols-4"}`}>
      {rows.map((r) => (
        <div key={r.name} className="min-w-0 border-ui-line px-5 py-4 max-lg:[&:nth-child(even)]:border-l max-lg:[&:nth-child(n+3)]:border-t lg:[&:not(:first-child)]:border-l">
          <dt className="text-[13px] font-medium text-ui-ink2">{r.name}</dt>
          <dd className={`font-display mt-1 break-words text-[1.375rem] leading-tight tracking-[-0.02em] ${r.tone === "bad" ? "text-ui-bad" : r.tone === "good" ? "text-ui-good" : r.tone === "warn" ? "text-ui-warn" : ""}`}>{r.value}</dd>
          {r.text && <dd className="mt-1 text-[13px] leading-snug text-ui-ink2">{r.text}</dd>}
        </div>
      ))}
    </dl>
  );
}

/** A table that looks the same everywhere and scrolls inside its own box on a small screen. */
export function Table({ label, head, children, min = "40rem" }: { label: string; head: ReactNode[]; children: ReactNode; min?: string }) {
  return (
    <div className="overflow-x-auto" tabIndex={0} role="group" aria-label={`${label}, scrolls sideways`}>
      <table className="w-full text-left text-[15px] leading-snug [&_td]:px-5 [&_td]:py-3 [&_td]:align-top [&_tbody_th]:px-5 [&_tbody_th]:py-3 [&_tbody_th]:align-top [&_tbody_th]:font-semibold [&_tbody_tr]:border-t [&_tbody_tr]:border-ui-line" style={{ minWidth: min }}>
        <thead className="bg-ui-well text-[13px] text-ui-ink2"><tr>{head.map((h, i) => <th key={i} scope="col" className="px-5 py-2.5 font-medium">{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

export const Go = ({ to, children, look = "btn-secondary" }: { to: string; children: ReactNode; look?: string }) => <Link href={to} className={`${look} text-sm`}>{children}</Link>;
export const short = (title: string) => title.replace(/ \(\d+ alert.*\)$/, "");
export const capital = (s: string) => s[0].toUpperCase() + s.slice(1);
