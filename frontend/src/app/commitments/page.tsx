import type { Metadata } from "next";

import CommitmentsPageClient from "@/components/commitments/CommitmentsPageClient";

export const metadata: Metadata = { title: "Commitments — ORBIQT", description: "Monitor confidence-backed delivery promises and escalation state." };

export default function CommitmentsPage() {
  return <CommitmentsPageClient />;
}
