import { WakeApi } from "@/components/WakeApi";
import { Navbar } from "@/components/Navbar";
import { Hero } from "@/components/Hero";
import { Overview } from "@/components/Overview";
import { PipelineSection } from "@/components/PipelineSection";
import { GovernanceFooter } from "@/components/GovernanceFooter";

export default function Home() {
  return (
    <main>
      <WakeApi />
      <Navbar />
      <Hero />
      <Overview />
      <PipelineSection />
      <GovernanceFooter />
    </main>
  );
}
