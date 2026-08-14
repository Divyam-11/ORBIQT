import type { Metadata } from "next";

import PayloadsPageClient from "@/components/payloads/PayloadsPageClient";

export const metadata: Metadata = {
  title: "Payload Scheduling — ORBIQT",
  description: "Compare payload windows, surface pass conflicts, and choose a preferred satellite transmission window.",
};

export default function PayloadsPage() {
  return <PayloadsPageClient />;
}
