"use client";

import { Info, LoaderCircle } from "lucide-react";
import { useQuery } from "@tanstack/react-query";

import SnrBadge from "@/components/snr/SnrBadge";
import SnrHistoryPanel from "@/components/snr/SnrHistoryPanel";
import { fetchSnr } from "@/lib/api/client";

const NORAD_BY_NAME: Record<string, number> = { "ISS (ZARYA)": 25544, "NOAA 19": 33591, "SENTINEL-1A": 39634 };

export default function MissionSnrPanel({ satellite }: { satellite: string }) {
  const norad = NORAD_BY_NAME[satellite];
  const query = useQuery({ queryKey: ["snr-reading", norad], queryFn: ({ signal }) => fetchSnr(norad, signal), enabled: Boolean(norad), staleTime: 1000 * 60 });
  if (!norad) return <div className="operations-empty"><Info size={18} /> No measured SNR catalogue mapping is available for {satellite}.</div>;
  return <section className="mission-snr-section" aria-label="Measured or estimated SNR"><div className="operations-section-heading"><div><div className="eyebrow">SIGNAL PROVENANCE</div><h2>Measured or estimated<span className="dot">?</span></h2></div><span className="section-aside">The source is part of the result.</span></div>{query.isLoading ? <div className="operations-loading"><LoaderCircle className="spin" size={18} /> Reading SNR source</div> : query.data ? <><SnrBadge reading={query.data} /><SnrHistoryPanel norad={norad} /></> : <div className="operations-empty"><Info size={18} /> SNR reading unavailable for this pass.</div>}</section>;
}
