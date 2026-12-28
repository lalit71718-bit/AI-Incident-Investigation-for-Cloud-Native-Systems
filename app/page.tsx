import { WakeApi } from "@/components/WakeApi";
import { Navbar } from "@/components/Navbar";
import { Hero } from "@/components/Hero";
import { Overview } from "@/components/Overview";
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

      <section id="architecture" data-nav-theme="light" className="surface-cream scroll-mt-16 px-5 py-20 md:px-10 md:py-28">
        <div className="mx-auto max-w-[1340px]">
          <h2 className="font-display max-w-3xl text-balance text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">What AEGIS can do, and what it never does by itself</h2>
          <p className="mt-5 max-w-2xl text-[17px] leading-relaxed text-[rgba(5,5,5,0.68)]">
            Built within strict SRE boundaries: no autonomous changes, full telemetry provenance, and measurable comparison
            against a baseline.
          </p>
          <FeatureGrid />
        </div>
      </section>

      <section id="evaluation" data-nav-theme="light" className="surface-alabaster scroll-mt-16 border-y border-[rgba(5,5,5,0.1)] px-5 py-20 md:px-10 md:py-28">
        <div className="mx-auto max-w-[1340px]">
          <h2 className="font-display max-w-3xl text-balance text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">How we test it: known faults, and the misses too</h2>
          <p className="mt-5 max-w-2xl text-[17px] leading-relaxed text-[rgba(5,5,5,0.68)]">
            Reproducible fault injections, baseline comparison and transparent reporting, including misses and API degradation.
          </p>
          <div className="mt-8">
            <GlassCarousel results={loadResults()} />
          </div>
        </div>
      </section>

      <PipelineSection />
      <GovernanceFooter />
    </main>
  );
}
