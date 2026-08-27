"use client";

import { Cloud, Droplets, MapPinned, RadioTower, Sun, ThermometerSun } from "lucide-react";

import SpotlightCard from "@/components/SpotlightCard";
import { formatNumber } from "@/lib/analytics/formatters";
import type { LinkBudgetConfig, PassMinute } from "@/lib/api/types";

function Field({ icon: Icon, label, value, detail }: { icon: typeof Cloud; label: string; value: string; detail: string }) {
  return <div className="simulator-environment-field"><span><Icon size={15} /> {label}</span><strong>{value}</strong><small>{detail}</small></div>;
}

export default function EnvironmentPanel({ minute, config }: { minute?: PassMinute; config: LinkBudgetConfig }) {
  return (
    <section className="simulator-context-grid" aria-label="Current atmospheric and orbital context">
      <SpotlightCard className="simulator-environment-card" spotlightColor="rgba(242, 121, 27, 0.1)">
        <div className="simulator-card-kicker"><Cloud size={16} /> ATMOSPHERIC + SPACE WEATHER</div>
        {minute ? (
          <div className="simulator-environment-fields">
            <Field icon={Cloud} label="Cloud cover" value={`${formatNumber(minute.cloud_cover, 0)}%`} detail="Forecast input" />
            <Field icon={Droplets} label="Humidity" value={`${formatNumber(minute.humidity, 0)}%`} detail="Forecast input" />
            <Field icon={RadioTower} label="Planetary K-index" value={formatNumber(minute.k_index, 1)} detail="0–9 · one pass reading" />
            <Field icon={Sun} label="F10.7 solar flux" value={`${formatNumber(minute.f107_flux, 0)} sfu`} detail="Constant model input" />
          </div>
        ) : <div className="simulator-context-empty">Atmospheric values appear with the selected minute.</div>}
        <p className="simulator-provenance"><ThermometerSun size={14} /> Weather is forecast context used by the pass model. F10.7 is held from the latest NOAA observation across this pass.</p>
      </SpotlightCard>
      <SpotlightCard className="simulator-position-card" spotlightColor="rgba(101, 214, 146, 0.1)">
        <div className="simulator-card-kicker"><MapPinned size={16} /> ORBITAL POSITION</div>
        {minute ? (
          <div className="simulator-position-fields">
            <div><span>Sub-satellite latitude</span><strong>{formatNumber(minute.sat_lat, 4)}°</strong></div>
            <div><span>Sub-satellite longitude</span><strong>{formatNumber(minute.sat_lon, 4)}°</strong></div>
            <div><span>Ground station</span><strong>{formatNumber(config.lat, 3)}°, {formatNumber(config.lon, 3)}°</strong></div>
            <div><span>Coordinate source</span><strong>Pass geometry</strong></div>
          </div>
        ) : <div className="simulator-context-empty">The playback track will follow the current minute.</div>}
        <p className="simulator-provenance"><RadioTower size={14} /> The simulator displays a sub-satellite ground track; this endpoint does not return orbital altitude.</p>
      </SpotlightCard>
    </section>
  );
}
