"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { PageHead } from "../app/Shell";

const VIEWS = [["operations", "Operations"], ["confidence", "Platform confidence"]] as const;
type View = (typeof VIEWS)[number][0];

/** Two views of the dashboard: the running system, and how far AEGIS itself is proven. The address keeps the view. */
export function DashboardViews({ operations, trust }: { operations: React.ReactNode; trust: React.ReactNode }) {
  const [view, setView] = useState<View>("operations");
  useEffect(() => {
    const read = () => setView(window.location.hash === "#confidence" ? "confidence" : "operations");
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  const show = (v: View) => { setView(v); window.history.replaceState(null, "", v === "confidence" ? "#confidence" : window.location.pathname); };
  return (
    <>
      <PageHead title="Dashboard"><Link href="/workbench" className="btn-primary">Open the workbench</Link></PageHead>
      <div role="tablist" aria-label="Dashboard" className="mb-5 flex gap-5 border-b border-ui-line">
        {VIEWS.map(([id, label], n) => (
          <button key={id} type="button" role="tab" id={`view-${id}`} aria-selected={view === id} aria-controls={`panel-${id}`} tabIndex={view === id ? 0 : -1} onClick={() => show(id)}
            onKeyDown={(e) => { if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return; const other = VIEWS[(n + 1) % VIEWS.length][0]; show(other); document.getElementById(`view-${other}`)?.focus(); }}
            className={`-mb-px min-h-10 border-b-2 text-sm font-semibold ${view === id ? "border-ui-brand text-ui-ink" : "border-transparent text-ui-ink2 hover:text-ui-ink"}`}>{label}</button>
        ))}
      </div>
      <div role="tabpanel" id="panel-operations" aria-labelledby="view-operations" hidden={view !== "operations"}>{operations}</div>
      <div role="tabpanel" id="panel-confidence" aria-labelledby="view-confidence" hidden={view !== "confidence"}>{trust}</div>
    </>
  );
}
