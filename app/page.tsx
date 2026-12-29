import { WakeApi } from "@/components/WakeApi";
import { Navbar } from "@/components/Navbar";
import { Hero } from "@/components/Hero";
import { Plan } from "@/components/landing/Plan";
import { Records } from "@/components/landing/Records";
import { GovernanceFooter } from "@/components/GovernanceFooter";

export default function Home() {
  return (
    <main>
      <WakeApi />
      <Navbar />
      <Hero />
      <Plan />
      <Records />
      <GovernanceFooter />
    </main>
  );
}
