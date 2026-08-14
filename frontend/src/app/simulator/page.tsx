import type { Metadata } from "next";

import SimulatorPageClient from "@/components/simulator/SimulatorPageClient";

export const metadata: Metadata = {
  title: "Pass Simulator — ORBIQT",
  description: "Replay a predicted satellite pass minute by minute and inspect the modelled link context.",
};

export default function SimulatorPage() {
  return <SimulatorPageClient />;
}
