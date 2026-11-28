import type { Metadata } from "next";
import { Hero } from "@/components/marketing/hero";
import { HowItWorks } from "@/components/marketing/how-it-works";
import { FeaturesSection } from "@/components/marketing/features-section";
import { StatsSection } from "@/components/marketing/stats-section";
import { CtaSection } from "@/components/marketing/cta-section";

export const metadata: Metadata = {
  title: "CareSync AI: AI-Assisted Pterygium Screening",
  description:
    "AI-assisted pterygium screening for high-risk outdoor workers. ASHA workers capture a single smartphone image, and urgent cases are referred directly to the nearest ophthalmologist.",
};

export default function LandingPage() {
  return (
    <>
      <Hero />
      <HowItWorks />
      <FeaturesSection />
      <StatsSection />
      <CtaSection />
    </>
  );
}
