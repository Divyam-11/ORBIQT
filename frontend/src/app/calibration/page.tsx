import type { Metadata } from "next";

import CalibrationPageClient from "@/components/calibration/CalibrationPageClient";

export const metadata: Metadata = { title: "Calibration — ORBIQT", description: "Inspect reliability and Brier score for delivery commitments." };

export default function CalibrationPage() {
  return <CalibrationPageClient />;
}
