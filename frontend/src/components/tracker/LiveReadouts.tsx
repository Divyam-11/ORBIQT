"use client";

import { Activity, ArrowUpRight, Clock3, Gauge, MapPinned, Ruler, Satellite } from "lucide-react";
import type { LinkBudgetConfig, LiveOrbitResponse } from "@/lib/api/types";
import { formatNumber } from "@/lib/analytics/formatters";
import { formatAge, formatCoordinate, horizonState } from "@/lib/tracker/types";
import SpotlightCard from "@/components/SpotlightCard";

function Readout({ icon: Icon, label, value, detail, tone = "neutral" }: { icon: typeof Activity; label: string; value: string; detail?: string; tone?: "neutral" | "positive" | "muted" }) {
  return (
    <div className={`tracker-readout tracker-readout-${tone}`}>
      <div className="tracker-readout-label"><Icon size={14} /> <span>{label}</span></div>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </div>
  );
}

export default function LiveReadouts({ data, config, updatedAt }: { data?: LiveOrbitResponse; config: LinkBudgetConfig; updatedAt: number }) {
  const position = data?.current_position;
  const visible = Boolean(position && position.elevation_deg > 0);
  const updated = updatedAt ? new Date(updatedAt).toISOString() : null;
  return (
    <aside className="tracker-readout-rail" aria-labelledby="tracker-readouts-title">
      <div className="tracker-rail-heading">
        <div><div className="eyebrow">GEOMETRY READOUTS</div><h2 id="tracker-readouts-title">Live link state<span className="dot">.</span></h2></div>
        <Satellite size={18} aria-hidden="true" />
      </div>
      <SpotlightCard className="tracker-readout-surface" spotlightColor="rgba(242, 121, 27, 0.13)">
        {position ? (
          <>
            <div className={`tracker-horizon-state ${visible ? "is-visible" : "is-below"}`}><span className="tracker-horizon-pulse" /><span>{horizonState(position.elevation_deg)}</span><small>{data?.satellite}</small></div>
            <div className="tracker-readout-grid">
              <Readout icon={Gauge} label="Elevation" value={`${formatNumber(position.elevation_deg, 2)}°`} detail={visible ? "Above 0° mask" : "Below 0° mask"} tone={visible ? "positive" : "muted"} />
              <Readout icon={Ruler} label="Slant range" value={`${formatNumber(position.slant_range_km, 1)} km`} detail="Station to satellite" />
              <Readout icon={ArrowUpRight} label="Altitude" value={`${formatNumber(position.alt, 1)} km`} detail="Current orbital height" />
              <Readout icon={Clock3} label="Last update" value={formatAge(updated)} detail="Live-orbit response" />
            </div>
            <div className="tracker-coordinates">
              <div><MapPinned size={14} /><span>Sub-satellite point</span></div>
              <strong>{formatCoordinate(position.lat, "N", "S")}</strong>
              <strong>{formatCoordinate(position.lng, "E", "W")}</strong>
            </div>
            <div className="tracker-readout-note"><Activity size={14} /><span>Readouts are calculated from the backend geometry response. Synthetic attenuation and live SNR are intentionally omitted.</span></div>
          </>
        ) : (
          <div className="tracker-readout-empty"><Satellite size={24} /><strong>Waiting for a live fix</strong><span>Readouts will populate when the selected satellite returns its first position.</span></div>
        )}
      </SpotlightCard>
      <div className="tracker-station-chip"><MapPinned size={14} /><span>Station</span><strong>{formatNumber(config.lat, 3)}°, {formatNumber(config.lon, 3)}°</strong></div>
    </aside>
  );
}
