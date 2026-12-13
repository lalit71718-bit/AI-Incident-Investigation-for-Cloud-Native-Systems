"use client";

import { useState } from "react";
import Link from "next/link";
import { Logo } from "./Logo";

const repoUrl = process.env.NEXT_PUBLIC_REPO_URL || "";
const feedbackUrl = process.env.NEXT_PUBLIC_FEEDBACK_URL || "";

const boundaries = [
  "Team-owned test clusters only. No client or employer production logs.",
  "No cluster credentials: actions are dry-run text. API keys stay server-side.",
  "Secrets are redacted before anything reaches the model.",
  "Diagnoses stay hypotheses until a human confirms them.",
  "A prototype, not autonomous operations and not production-ready.",
];

export function GovernanceFooter() {
  const [status, setStatus] = useState<"idle" | "sending" | "saved" | "sent" | "error">("idle");

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = Object.fromEntries(new FormData(form).entries());
    setStatus("sending");
    try {
      if (feedbackUrl) {
        const res = await fetch(feedbackUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        });
        if (!res.ok) throw new Error(String(res.status));
        setStatus("sent");
      } else {
        const prev = JSON.parse(localStorage.getItem("aegis-feedback") || "[]");
        localStorage.setItem("aegis-feedback", JSON.stringify([...prev, { ...data, at: new Date().toISOString() }]));
        setStatus("saved");
      }
      form.reset();
    } catch {
      setStatus("error");
    }
  }

  const field =
    "w-full rounded-2xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-4 py-3 text-[15px] outline-none transition focus:border-[#050505] focus:ring-2 focus:ring-[#e048c4]";

  return (
    <>
      <section id="contact" data-nav-theme="light" className="surface-cream px-5 py-24 md:px-10 md:py-32">
        <div className="mx-auto grid max-w-[1300px] gap-14 lg:grid-cols-2">
          <div>
            <p className="font-mono-ui mb-6 text-[11px] tracking-[0.3em] text-[#050505]/60">05 / GOVERNANCE</p>
            <h2 className="font-display text-[clamp(2.4rem,5.4vw,4.8rem)] leading-[0.98]">Inspect the Benchmark.</h2>
            <p className="mt-6 max-w-md text-[15px] leading-relaxed text-[rgba(5,5,5,0.68)]">
              Scope is deliberately narrow so the evaluation can be repeated by anyone with a laptop.
            </p>
            <ul className="mt-8 space-y-3">
              {boundaries.map((b) => (
                <li key={b} className="flex gap-3 text-[15px] leading-snug">
                  <span className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#e048c4] text-xs font-bold text-[#050505]">✓</span>
                  {b}
                </li>
              ))}
            </ul>
            <div className="mt-9 flex flex-wrap gap-4">
              {repoUrl ? (
                <a
                  href={repoUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn-secondary text-sm"
                >
                  GitHub Repository ↗
                </a>
              ) : (
                <span className="rounded-full border border-dashed border-black/30 px-7 py-3 text-sm font-semibold text-black/45" title="Set NEXT_PUBLIC_REPO_URL">
                  GitHub Repository (link coming)
                </span>
              )}
              <Link href="/dashboard" className="btn-primary text-sm">
                Launch Live Workbench ↗
              </Link>
            </div>
          </div>

          <form onSubmit={onSubmit} className="space-y-4 rounded-[28px] border border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] p-6 md:p-8">
            <h3 className="font-display text-2xl">Scenario or practitioner feedback</h3>
            <label className="block text-sm font-medium">
              Name
              <input name="name" required autoComplete="name" className={`${field} mt-1.5`} placeholder="Your name" />
            </label>
            <label className="block text-sm font-medium">
              Role / Team
              <input name="role" autoComplete="organization-title" className={`${field} mt-1.5`} placeholder="SRE, platform team, student…" />
            </label>
            <label className="block text-sm font-medium">
              Scenario or feedback
              <textarea name="message" required rows={5} className={`${field} mt-1.5 resize-none`} placeholder="Which incident type should we test, or what would you change?" />
            </label>
            <button
              type="submit"
              disabled={status === "sending"}
              className="btn-primary text-sm disabled:opacity-60"
            >
              {status === "sending" ? "Sending…" : "Send feedback ↗"}
            </button>
            <p role="status" className="min-h-5 text-sm text-[rgba(5,5,5,0.68)]">
              {status === "sent" && "Thanks, your feedback was sent."}
              {status === "saved" && "Saved in this browser. Set NEXT_PUBLIC_FEEDBACK_URL to deliver it to the team."}
              {status === "error" && "Could not send. Please try again."}
            </p>
          </form>
        </div>
      </section>

      <footer data-nav-theme="dark" className="bg-[#050505] px-5 py-14 text-[#ece8dc] md:px-10">
        <div className="mx-auto flex max-w-[1300px] flex-col gap-10 md:flex-row md:items-end md:justify-between">
          <div className="max-w-md">
            <Logo className="h-9" tone="cream" />
            <p className="mt-4 text-sm leading-relaxed text-[#ece8dc]/65">
              Evidence-backed incident investigation for cloud-native systems. Built for the NTT DATA challenge at CODERED&apos;26 by
              team 404BRAIN. Gemini output is treated as a proposal, never as certified fact.
            </p>
          </div>
          <nav aria-label="Footer" className="font-mono-ui flex flex-wrap gap-x-8 gap-y-3 text-xs tracking-[0.14em] text-[#ece8dc]/75">
            <a href="#architecture" className="transition hover:text-[#e048c4]">DOCUMENTATION</a>
            <a href="#evaluation" className="transition hover:text-[#e048c4]">EVALUATION SCRIPT</a>
            <Link href="/dashboard" className="transition hover:text-[#e048c4]">DEMO WALKTHROUGH</Link>
          </nav>
        </div>
      </footer>
    </>
  );
}
