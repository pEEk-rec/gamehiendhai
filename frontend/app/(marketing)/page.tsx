import type { Metadata } from "next";
import { Hero } from "@/components/marketing/hero";
import { HowItWorks } from "@/components/marketing/how-it-works";
import { FeaturesSection } from "@/components/marketing/features-section";
import { StatsSection } from "@/components/marketing/stats-section";
import { CtaSection } from "@/components/marketing/cta-section";

export const metadata: Metadata = {
  title: "CareSync AI: Early Pterygium Screening",
  description:
    "The sun leaves a mark. We catch it before it spreads. ASHA workers screen outdoor workers for pterygium with a phone photo; urgent cases go straight to the nearest eye doctor.",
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
