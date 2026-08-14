import type { Metadata } from "next";

import TrackerPageClient from "@/components/tracker/TrackerPageClient";

export const metadata: Metadata = {
  title: "Live Tracker — ORBIQT",
  description: "Track a selected satellite, its ground-station visibility, and the next usable contact window.",
};

export default function TrackerPage() {
  return <TrackerPageClient />;
}
