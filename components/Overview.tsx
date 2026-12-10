import { CapabilityMarquee } from "./CapabilityMarquee";

export function Overview() {
  return (
    <section
      id="overview"
      data-nav-theme="light"
      className="surface-alabaster relative overflow-hidden px-5 py-24 md:px-10 md:py-36"
    >
      <div className="mx-auto max-w-[1300px]">
        <p className="font-mono-ui mb-8 text-[11px] tracking-[0.3em] text-[#050505]/70">01 / PROBLEM &amp; DIRECTION</p>
        <h2 className="font-display max-w-5xl text-balance text-[clamp(1.9rem,4.4vw,3.8rem)] leading-[1.05] text-[#050505]">
          <span className="text-[#e048c4]">AEGIS</span> turns noisy microservice alerts into verifiable root-cause hypotheses, linking
          every claim to exact logs, metric spikes and trace spans.
        </h2>
        <div className="mt-10 grid max-w-5xl gap-6 text-[15px] leading-relaxed text-[rgba(5,5,5,0.68)] md:grid-cols-2">
          <p>
            On-call engineers jump between dashboards, logs, traces and runbooks while an alert storm hides the first fault.
            We pick one user, one bottleneck and one measurable outcome: find the faulty service and the likely cause faster.
          </p>
          <p>
            Focus: <span className="text-[#050505] font-semibold">root-cause localization</span> with change-aware context. Every conclusion
            carries its evidence, uncertainty is shown, and nothing in the system changes without explicit human approval.
          </p>
        </div>
      </div>
      <CapabilityMarquee />
    </section>
  );
}
