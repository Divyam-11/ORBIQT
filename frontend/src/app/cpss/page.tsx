import type { Metadata } from "next";

import CpssPageClient from "@/components/cpss/CpssPageClient";
import "./cpss.css";

export const metadata: Metadata = {
  title: "CPSS Scheduling — ORBIQT",
  description:
    "Run the factorized channel-predictive semantic scheduler live against your own satellite fleet and inspect the three gates behind every downlink decision.",
};

export default function CpssPage() {
  return <CpssPageClient />;
}
