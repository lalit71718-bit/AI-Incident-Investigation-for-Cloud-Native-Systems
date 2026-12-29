"use client";

import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

export type PickerGroup = { title?: string; items: { id: string; label: string; hint?: string }[] };

/** One choice from a list. Our own list opens below the field; the one of the system lies over it and looks different on every computer. */
export function Picker({ label, value, groups, onPick, disabled, className = "", icon, placeholder = "", required }: { label: string; value: string; groups: PickerGroup[]; onPick: (id: string) => void; disabled?: boolean; className?: string; icon?: ReactNode; placeholder?: string; required?: boolean }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null), list = useRef<HTMLDivElement>(null), field = useRef<HTMLButtonElement>(null), id = useId();
  const options = () => [...(box.current?.querySelectorAll<HTMLElement>("[role=option]") ?? [])];
  // The list is placed on the screen itself, so that no table or card around it can cut it off. It opens upwards when there is no room below.
  useLayoutEffect(() => {
    const l = list.current, f = field.current;
    if (!open || !l || !f) return;
    const place = () => {
      const r = f.getBoundingClientRect(), below = innerHeight - r.bottom - 14, above = r.top - 14, up = below < Math.min(l.scrollHeight + 2, 220) && above > below;
      l.style.minWidth = `${r.width}px`; l.style.maxWidth = `${Math.min(innerWidth - 16, Math.max(r.width, 352))}px`;
      l.style.maxHeight = `${Math.min(320, up ? above : below)}px`;
      l.style.left = `${Math.max(8, Math.min(r.left, innerWidth - l.offsetWidth - 8))}px`;
      l.style.top = up ? `${r.top - 6 - l.offsetHeight}px` : `${r.bottom + 6}px`;
    };
    place();
    addEventListener("scroll", place, true); addEventListener("resize", place);
    return () => { removeEventListener("scroll", place, true); removeEventListener("resize", place); };
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const all = options();
    (all.find((o) => o.getAttribute("aria-selected") === "true") ?? all[0])?.focus({ preventScroll: true });
    const outside = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  const close = () => { setOpen(false); field.current?.focus(); };
  const pick = (to: string) => { close(); if (to !== value) onPick(to); };
  function keys(e: KeyboardEvent) {
    const all = options(), at = all.indexOf(document.activeElement as HTMLElement);
    if (!open) { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setOpen(true); } return; }
    if (e.key === "Tab") return setOpen(false);
    const to = e.key === "ArrowDown" ? Math.min(at + 1, all.length - 1) : e.key === "ArrowUp" ? Math.max(at - 1, 0) : e.key === "Home" ? 0 : e.key === "End" ? all.length - 1 : -1;
    if (to >= 0) { e.preventDefault(); all[to]?.focus(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if ((e.key === "Enter" || e.key === " ") && at >= 0) { e.preventDefault(); pick(all[at].dataset.value!); }
    else if (e.key.length === 1) all.find((o, i) => i > at && o.textContent?.toLowerCase().startsWith(e.key.toLowerCase()))?.focus();
  }
  const now = groups.flatMap((g) => g.items).find((i) => i.id === value)?.label ?? placeholder;
  return (
    <div ref={box} onKeyDown={keys} className={`relative min-w-0 ${className}`}>
      {required && <input aria-label={label} tabIndex={-1} aria-hidden="true" required value={value} onChange={() => {}} className="pointer-events-none absolute bottom-0 left-3 h-px w-px opacity-0" />}
      <button ref={field} type="button" disabled={disabled} onClick={() => setOpen((o) => !o)} data-value={value} aria-haspopup="listbox" aria-expanded={open} aria-controls={id} aria-label={`${label}: ${now}`}
        className={`flex h-10 w-full items-center gap-2 rounded-lg border px-3 text-left text-sm font-semibold text-ui-ink disabled:opacity-60 ${open ? "border-ui-line2 bg-ui-hover" : "border-ui-line bg-ui-field hover:border-ui-line2"}`}>
        {icon}<span className="min-w-0 flex-1 truncate">{now}</span>
        <svg aria-hidden="true" viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" className={`shrink-0 text-ui-ink2 transition-transform ${open ? "rotate-180" : ""}`}><path d="M5.5 8l4.500 4.500L14.500 8" /></svg>
      </button>
      <div ref={list} id={id} role="listbox" aria-label={label} hidden={!open} className="fixed z-50 w-max overflow-y-auto rounded-lg border border-ui-line2 bg-ui-field p-1 shadow-lg">
        {groups.filter((g) => g.items.length).map((g, n) => (
          <div key={g.title ?? n} role="group" aria-label={g.title ?? label} className={n ? "mt-1 border-t border-ui-line pt-1" : ""}>
            {g.title && <p aria-hidden="true" className="px-2.5 pb-1 pt-1.5 text-[13px] font-medium text-ui-ink2">{g.title}</p>}
            {g.items.map((i) => (
              <div key={i.id} role="option" tabIndex={-1} aria-selected={i.id === value} data-value={i.id} onClick={() => pick(i.id)}
                className="flex min-h-9 cursor-pointer items-center gap-2 rounded-md px-2.5 py-1.5 text-sm font-medium text-ui-ink hover:bg-ui-hover focus:bg-ui-hover focus-visible:!outline-none">
                <span className="min-w-0 flex-1 break-words">{i.label}{i.hint && <span className="block text-[13px] font-normal text-ui-ink2">{i.hint}</span>}</span>{i.id === value && <span aria-hidden="true">✓</span>}
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

/** A field of a form with its name above it: the same list, for a value and its options. */
export function Select({ label, value, options, onChange, quiet, className = "", ...rest }: { label: string; value: string; options: (readonly [string, string])[]; onChange: (value: string) => void; quiet?: boolean; className?: string; disabled?: boolean; required?: boolean; placeholder?: string }) {
  return (
    <div className={`min-w-0 ${className}`}>
      {!quiet && <span aria-hidden="true" className="mb-1 block">{label}</span>}
      <Picker label={label} value={value} groups={[{ items: options.map(([id, text]) => ({ id, label: text })) }]} onPick={onChange} {...rest} />
    </div>
  );
}
