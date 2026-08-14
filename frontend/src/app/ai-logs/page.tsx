import type { Metadata } from "next";

import InferenceLogsPageClient from "@/components/inference/InferenceLogsPageClient";

export const metadata: Metadata = {
  title: "Inference History — ORBIQT",
  description: "Review stored satellite-pass model decisions, SHAP receipts, feature influence, latency, and factual inference events.",
};

export default function InferenceLogsPage() {
  return <InferenceLogsPageClient />;
}
