import { WakeApi } from "@/components/WakeApi";
import { Navbar } from "@/components/Navbar";
import { Hero } from "@/components/Hero";
import { Overview } from "@/components/Overview";
import { ShutterDivider } from "@/components/ShutterDivider";
import { FeatureGrid } from "@/components/FeatureGrid";
import { GlassCarousel } from "@/components/GlassCarousel";
import { PipelineSection } from "@/components/PipelineSection";
import { GovernanceFooter } from "@/components/GovernanceFooter";
import { loadResults } from "@/lib/results";

export const dynamic = "force-dynamic";

export default function Home() {
  return (
    <main>
      <WakeApi />
      <Navbar />
      <Hero />
      <Overview />
      <ShutterDivider />

      <section id="architecture" data-nav-theme="light" className="surface-cream -mt-px px-5 pb-24 md:px-10 md:pb-32">
        <div className="mx-auto max-w-[1300px]">
          <p className="font-mono-ui mb-6 text-[11px] tracking-[0.3em] text-[#050505]/60">02 / CAPABILITIES</p>
          <h2 className="font-display text-[clamp(2.4rem,6vw,5.2rem)] leading-[0.96]">Capabilities</h2>
          <p className="mt-5 max-w-2xl text-[17px] leading-relaxed text-[rgba(5,5,5,0.68)]">
            Built within strict SRE boundaries: no autonomous changes, full telemetry provenance, and measurable comparison
            against a baseline.
          </p>
          <FeatureGrid />
        </div>
      </section>

      <section id="evaluation" data-nav-theme="light" className="surface-alabaster px-5 pb-24 md:px-10 md:pb-32">
        <div className="mx-auto max-w-[1300px]">
          <p className="font-mono-ui mb-6 text-[11px] tracking-[0.3em] text-[#050505]/60">03 / EVALUATION</p>
          <h2 className="font-display text-[clamp(2.4rem,6vw,5.2rem)] leading-[0.96]">Evaluation &amp; Scenarios</h2>
          <p className="mt-5 max-w-2xl text-[17px] leading-relaxed text-[rgba(5,5,5,0.68)]">
            Reproducible fault injections, baseline comparison and transparent reporting, including misses and API degradation.
          </p>
          <div className="mt-10">
            <GlassCarousel results={loadResults()} />
          </div>
        </div>
      </section>

      <PipelineSection />
      <GovernanceFooter />
    </main>
  );
}
