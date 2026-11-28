import { Fraunces, Manrope } from "next/font/google";
import { Navbar } from "@/components/marketing/navbar";
import { Footer } from "@/components/marketing/footer";

// Marketing-only typography. The theme maps font-serif/font-sans to these two
// variables, so redefining them here restyles the landing pages without
// touching the doctor, patient, NGO or ASHA apps.
const fraunces = Fraunces({
  variable: "--font-cormorant",
  subsets: ["latin"],
  weight: ["300", "400", "500", "600"],
  style: ["normal", "italic"],
  display: "swap",
});

const manrope = Manrope({
  variable: "--font-jost",
  subsets: ["latin"],
  weight: ["300", "400", "500", "600"],
  display: "swap",
});

export default function MarketingLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className={`${fraunces.variable} ${manrope.variable} font-sans`}>
      <Navbar />
      <main>{children}</main>
      <Footer />
    </div>
  );
}
