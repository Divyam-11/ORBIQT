"use client";

import { Info } from "lucide-react";
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { PAYLOADS, windowEndOffset, type PayloadKey } from "@/lib/analytics/derivations";
import { formatNumber } from "@/lib/analytics/formatters";
import type { PassMinute, SimulatePassResponse, WindowResult } from "@/lib/api/types";
import { isWindowAvailable } from "@/lib/api/types";

type PassPlaybackChartProps = {
  result: SimulatePassResponse;
  selectedPayload: PayloadKey | null;
  currentIndex: number;
  onSelectPayload: (payload: PayloadKey | null) => void;
  onSeek: (index: number) => void;
};

function selectedWindow(result: SimulatePassResponse, payload: PayloadKey | null): WindowResult | undefined {
  if (!payload) return undefined;
  const window = result.payload_windows[payload];
  return isWindowAvailable(window) ? window : undefined;
}

function tooltipFormatter(value: unknown, name: unknown) {
  return [formatNumber(Number(value), 2), String(name)];
}

export default function PassPlaybackChart({ result, selectedPayload, currentIndex, onSelectPayload, onSeek }: PassPlaybackChartProps) {
  const data: PassMinute[] = result.pass_data;
  const selected = selectedWindow(result, selectedPayload);
  const selectedEnd = selected ? windowEndOffset(selected) : undefined;
  const currentOffset = data[currentIndex]?.minute_offset ?? 0;
  const bestOffset = result.best_time_instance.minute_offset;
  return (
    <section className="simulator-chart-section surface" aria-labelledby="simulator-chart-title">
      <div className="simulator-section-heading">
        <div><div className="eyebrow">PASS PROFILE</div><h2 id="simulator-chart-title">Watch the link quality move<span className="dot">.</span></h2></div>
        <div className="simulator-chart-note"><Info size={14} /> Click a minute to scrub</div>
      </div>
      <div className="simulator-payload-picker" aria-label="Selected payload window">
        <span className="simulator-picker-label">Highlight window</span>
        {PAYLOADS.map((payload) => {
          const window = result.payload_windows[payload.key];
          const available = isWindowAvailable(window);
          return (
            <button key={payload.key} type="button" disabled={!available} className={selectedPayload === payload.key ? "is-selected" : ""} onClick={() => onSelectPayload(selectedPayload === payload.key ? null : payload.key)} aria-pressed={selectedPayload === payload.key}>
              {payload.shortLabel} <span>{payload.duration}m</span>
            </button>
          );
        })}
        {selected && <small>{selectedPayload ? PAYLOADS.find((payload) => payload.key === selectedPayload)?.label : "Window"} · +{selected.start_minute_offset} to +{selectedEnd} min</small>}
      </div>
      <div className="simulator-chart-legend" aria-label="Chart legend">
        <span><i className="legend-line legend-green" /> SNR (dB)</span>
        <span><i className="legend-line legend-orange legend-dashed" /> Rank score (ordinal)</span>
        <span><i className="legend-line legend-yellow" /> Rain rate (mm/h)</span>
        <span><i className="legend-marker" /> Best minute</span>
      </div>
      <div className="simulator-chart-lane simulator-signal-lane" role="img" aria-label="SNR and ordinal rank score across the simulated pass">
        <div className="simulator-chart-axis-label simulator-chart-axis-left">Signal / model</div>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} syncId="simulator-pass" margin={{ top: 12, right: 18, left: 12, bottom: 4 }} onClick={(state) => {
            const index = Number(state?.activeTooltipIndex);
            if (Number.isFinite(index)) onSeek(index);
          }}>
            <CartesianGrid stroke="rgba(255,255,255,0.08)" strokeDasharray="3 5" vertical={false} />
            <XAxis dataKey="minute_offset" type="number" domain={[0, "dataMax"]} allowDecimals={false} tick={{ fill: "#9b9a93", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "rgba(255,255,255,0.12)" }} />
            <YAxis yAxisId="snr" tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={false} width={40} />
            <YAxis yAxisId="rank" orientation="right" tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={false} width={45} />
            <Tooltip cursor={{ stroke: "rgba(242,121,27,0.7)", strokeDasharray: "4 4" }} labelFormatter={(label) => `Minute offset ${label}`} formatter={tooltipFormatter} contentStyle={{ background: "#131412", border: "1px solid rgba(255,255,255,0.14)", borderRadius: 10, color: "#f5f3ee", fontSize: 12 }} />
            {selected && selectedEnd !== undefined && <ReferenceArea x1={selected.start_minute_offset} x2={selectedEnd} fill="#f2791b" fillOpacity={0.12} strokeOpacity={0} />}
            <ReferenceLine x={bestOffset} stroke="#ffbd65" strokeDasharray="4 4" label={{ value: "BEST", fill: "#ffbd65", fontSize: 10, position: "insideTop" }} />
            <ReferenceLine x={currentOffset} stroke="#f2791b" strokeWidth={2} label={{ value: "NOW", fill: "#f2791b", fontSize: 10, position: "insideBottom" }} />
            <Line yAxisId="snr" type="monotone" dataKey="snr_db" name="SNR (dB)" stroke="#65d692" strokeWidth={2.6} dot={false} activeDot={{ r: 4, fill: "#65d692", stroke: "#f5f3ee", strokeWidth: 2 }} isAnimationActive={false} />
            <Line yAxisId="rank" type="monotone" dataKey="rank_score" name="Rank score (ordinal)" stroke="#f2791b" strokeWidth={2.1} strokeDasharray="6 4" dot={false} activeDot={{ r: 4, fill: "#f2791b", stroke: "#f5f3ee", strokeWidth: 2 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <div className="simulator-chart-lane simulator-weather-lane" role="img" aria-label="Rain rate across the simulated pass">
        <div className="simulator-chart-axis-label simulator-chart-axis-left">Rain rate / mm/h</div>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} syncId="simulator-pass" margin={{ top: 4, right: 18, left: 12, bottom: 20 }} onClick={(state) => {
            const index = Number(state?.activeTooltipIndex);
            if (Number.isFinite(index)) onSeek(index);
          }}>
            <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 5" vertical={false} />
            <XAxis dataKey="minute_offset" type="number" domain={[0, "dataMax"]} allowDecimals={false} tick={{ fill: "#9b9a93", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "rgba(255,255,255,0.12)" }} label={{ value: "Minute offset (1 step = 1 simulated minute)", position: "insideBottom", fill: "#77776f", fontSize: 10, offset: -6 }} />
            <YAxis tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={false} width={40} />
            <Tooltip cursor={{ stroke: "rgba(242,121,27,0.7)", strokeDasharray: "4 4" }} labelFormatter={(label) => `Minute offset ${label}`} formatter={tooltipFormatter} contentStyle={{ background: "#131412", border: "1px solid rgba(255,255,255,0.14)", borderRadius: 10, color: "#f5f3ee", fontSize: 12 }} />
            {selected && selectedEnd !== undefined && <ReferenceArea x1={selected.start_minute_offset} x2={selectedEnd} fill="#f2791b" fillOpacity={0.12} strokeOpacity={0} />}
            <ReferenceLine x={bestOffset} stroke="#ffbd65" strokeDasharray="4 4" />
            <ReferenceLine x={currentOffset} stroke="#f2791b" strokeWidth={2} />
            <Line type="monotone" dataKey="rain_rate_mmh" name="Rain rate (mm/h)" stroke="#ffbd65" strokeWidth={2} dot={false} activeDot={{ r: 4, fill: "#ffbd65", stroke: "#131412", strokeWidth: 2 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="simulator-chart-footnote">Rank score is an unbounded ordinal model output, not a probability. SNR here is the pass-analysis model value and is not comparable with the live-orbit estimate.</p>
    </section>
  );
}
