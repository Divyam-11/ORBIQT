import type { Metadata } from "next";

import PlanPageClient from "@/components/plan/PlanPageClient";

export const metadata: Metadata = { title: "Plan — ORBIQT", description: "Build, inspect, explain, and replay a confidence-aware satellite contact plan." };

export default function PlanPage() {
  return <PlanPageClient />;
}
