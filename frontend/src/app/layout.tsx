import type { Metadata } from "next";
import { Poppins } from "next/font/google";
import Providers from "@/app/providers";
import Navbar from "@/components/Navbar";
import ScrollRevealObserver from "@/components/ScrollRevealObserver";
import "./globals.css";
import "cesium/Build/Cesium/Widgets/widgets.css";
import "../components/SideRays.css";
import "../components/TiltedCard.css";
import "../components/SpecularButton.css";
import "../components/SpotlightCard.css";
import "../components/BorderGlow.css";
import "../components/ShinyText.css";
import "../components/ScrollStack.css";
import "../components/GlassIcons.css";
import "../components/ScrollReveal.css";
import "./analytics/analytics.css";
import "./tracker/tracker.css";
import "./simulator/simulator.css";
import "./payloads/payloads.css";
import "./ai-logs/ai-logs.css";
import "./validation/validation.css";
// Last, so the space cursors win over the pointer rules in the component styles.
import "../components/SpaceCursor.css";

const poppins = Poppins({
  variable: "--font-poppins",
  subsets: ["latin"],
  display: "swap",
  weight: ["400", "500", "600", "700"],
});

export const metadata: Metadata = {
  title: "ORBIQT — Satellite Intelligence",
  description: "AI-powered satellite communication prediction and pass forecasting.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      data-scroll-behavior="smooth"
      className={`${poppins.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col" data-space-cursor>
        <Providers>
          <Navbar />
          <ScrollRevealObserver />
          <div className="app-content">{children}</div>
        </Providers>
      </body>
    </html>
  );
}
