"use client";

import { Circle, CircleDot, Radio, Satellite } from "lucide-react";

import type { SnrReading } from "@/lib/api/types";
import { formatNumber, formatUtc } from "@/lib/analytics/formatters";

export default function SnrBadge({ reading }: { reading: SnrReading }) {
  const measured = reading.type === "measured";
  return (
    <article className={`snr-badge ${measured ? "is-measured" : "is-estimated"}`} aria-label={`${reading.satellite} SNR ${measured ? "measured" : "estimated"}`}>
      <div className="snr-badge-top"><span><Satellite size={14} /> {reading.satellite}</span><span className="snr-badge-type">{measured ? <CircleDot size={13} /> : <Circle size={13} />}{measured ? "MEASURED" : "ESTIMATED"}</span></div>
      <div className="snr-badge-value"><span>SNR</span><strong>{formatNumber(reading.snr_db, 1)} <small>dB</small></strong></div>
      <div className="snr-badge-source"><Radio size={14} /><span>{reading.source}</span></div>
      <div className="snr-badge-meta"><span>{formatNumber(reading.frequency_mhz, 3)} MHz</span><span>{reading.station_id ? `GS ${reading.station_id}` : formatUtc(reading.timestamp)}</span>{reading.observation_id !== undefined && <span>obs {reading.observation_id}</span>}</div>
    </article>
  );
}
