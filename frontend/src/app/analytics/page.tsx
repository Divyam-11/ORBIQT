import type { Metadata } from "next";

import AnalyticsPageClient from "@/components/analytics/AnalyticsPageClient";

export const metadata: Metadata = {
  title: "Pass Analytics — ORBIQT",
  description: "Model the next satellite pass, compare payload windows, and inspect the explainable ranking decision.",
};

export default function AnalyticsPage() {
  return <AnalyticsPageClient />;
}
