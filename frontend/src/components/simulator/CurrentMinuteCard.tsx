"use client";

import { Activity, Gauge, MapPinned, Ruler, Sparkles, Timer, Umbrella } from "lucide-react";

import SpotlightCard from "@/components/SpotlightCard";
import { formatLocal, formatNumber, formatUtc } from "@/lib/analytics/formatters";
import type { PassMinute } from "@/lib/api/types";
import { isMinuteInsideWindow, positionInsideWindow } from "@/lib/simulator/derivations";
import type { PayloadKey } from "@/lib/analytics/derivations";
import { PAYLOADS } from "@/lib/analytics/derivations";
import type { PayloadWindow } from "@/lib/api/types";

type CurrentMinuteCardProps = {
  minute?: PassMinute;
  selectedPayload: PayloadKey | null;
  selectedWindow?: PayloadWindow;
  mounted: boolean;
};

function Readout({ icon: Icon, label, value, detail, tone = "neutral" }: { icon: typeof Activity; label: string; value: string; detail?: string; tone?: "neutral" | "positive" | "accent" }) {
  return (
    <div className={`simulator-readout simulator-readout-${tone}`}>
      <div><Icon size={14} /> <span>{label}</span></div>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </div>
  );
}

export default function CurrentMinuteCard({ minute, selectedPayload, selectedWindow, mounted }: CurrentMinuteCardProps) {
  const payload = selectedPayload ? PAYLOADS.find((item) => item.key === selectedPayload) : undefined;
  const inside = Boolean(minute && isMinuteInsideWindow(minute.minute_offset, selectedWindow));
  const windowPosition = minute && positionInsideWindow(minute.minute_offset, selectedWindow);
  return (
    <aside className="simulator-current-card" aria-labelledby="current-minute-title">
      <div className="simulator-section-heading simulator-current-heading">
        <div><div className="eyebrow">CURRENT MINUTE</div><h2 id="current-minute-title">Read the live playhead<span className="dot">.</span></h2></div>
        <Timer size={18} aria-hidden="true" />
      </div>
      <SpotlightCard className="simulator-current-surface" spotlightColor="rgba(242, 121, 27, 0.15)">
        {minute ? (
          <>
            <div className="simulator-time-readout"><span>UTC {formatUtc(minute.timestamp)}</span><strong>{mounted ? formatLocal(minute.timestamp, true) : "Local time loading"}</strong></div>
            {minute.is_best_predicted && <div className="simulator-best-badge"><Sparkles size={15} /> Model-selected best minute</div>}
            {inside && payload && <div className="simulator-window-badge"><Activity size={14} /> {payload.label} · minute {windowPosition} of {payload.duration}</div>}
            <div className="simulator-primary-readouts">
              <Readout icon={Gauge} label="Pass SNR" value={`${formatNumber(minute.snr_db, 2)} dB`} detail="Modelled link quality" tone="positive" />
              <Readout icon={Sparkles} label="Rank score" value={formatNumber(minute.rank_score, 3)} detail="Ordinal model output" tone="accent" />
            </div>
            <div className="simulator-secondary-readouts">
              <Readout icon={Umbrella} label="Rain rate" value={`${formatNumber(minute.rain_rate_mmh, 2)} mm/h`} />
              <Readout icon={Ruler} label="Slant range" value={`${formatNumber(minute.slant_range_km, 1)} km`} />
              <Readout icon={Gauge} label="Elevation" value={`${formatNumber(minute.elevation_deg, 2)}°`} detail={minute.elevation_deg >= 10 ? "Pass mask met" : "Below pass mask"} />
              <Readout icon={MapPinned} label="Ground track" value={`${formatNumber(minute.sat_lat, 2)}°, ${formatNumber(minute.sat_lon, 2)}°`} detail="Sub-satellite point" />
            </div>
          </>
        ) : (
          <div className="simulator-current-empty"><Timer size={25} /><strong>Awaiting a pass</strong><span>Run a simulation to place the playhead on a real pass minute.</span></div>
        )}
      </SpotlightCard>
    </aside>
  );
}
