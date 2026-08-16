"use client";

import { Info, LineChart as LineChartIcon, LoaderCircle } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import SpotlightCard from "@/components/SpotlightCard";
import { fetchSnrHistory } from "@/lib/api/client";
import { formatNumber } from "@/lib/analytics/formatters";

export default function SnrHistoryPanel({ norad, days = 30 }: { norad: number; days?: number }) {
  const query = useQuery({ queryKey: ["snr-history", norad, days], queryFn: ({ signal }) => fetchSnrHistory(norad, days, signal), staleTime: 1000 * 60 * 5 });
  const data = (query.data?.observations ?? []).map((item) => ({ ...item, elevation: item.elevation_deg ?? 0, measured: item.snr_db, physics: item.physics_snr_db ?? undefined }));
  return (
    <section className="snr-history-section" aria-labelledby="snr-history-title">
      <div className="operations-section-heading"><div><div className="eyebrow">MEASURED RESIDUAL</div><h2 id="snr-history-title">Where observation diverges from physics<span className="dot">.</span></h2></div><span className="section-aside"><LineChartIcon size={15} /> {days}-day history</span></div>
      <SpotlightCard className="snr-history-card" spotlightColor="rgba(101, 214, 146, 0.08)">
        {query.isLoading ? <div className="operations-loading"><LoaderCircle className="spin" size={18} /> Loading measured history</div> : query.isError ? <div className="operations-empty"><Info size={18} /><span>SNR history is not available for this satellite yet.</span></div> : data.length ? <div className="snr-history-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={data} margin={{ top: 12, right: 18, left: -12, bottom: 4 }}><CartesianGrid stroke="rgba(255,255,255,.08)" strokeDasharray="3 5" vertical={false} /><XAxis dataKey="elevation" type="number" tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={{ stroke: "rgba(255,255,255,.12)" }} unit="°" /><YAxis tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={false} unit=" dB" width={52} /><Tooltip labelFormatter={(value) => `Elevation ${value}°`} formatter={(value, name) => [value == null ? "—" : `${formatNumber(Number(value), 1)} dB`, name === "measured" ? "Measured" : "Physics"]} contentStyle={{ background: "#131412", border: "1px solid rgba(255,255,255,.14)", borderRadius: 10, color: "#f5f3ee", fontSize: 11 }} /><Legend wrapperStyle={{ color: "#9b9a93", fontSize: 11 }} /><Line type="monotone" dataKey="physics" name="Physics prediction" stroke="#f2791b" strokeWidth={2} dot={false} connectNulls /><Line type="monotone" dataKey="measured" name="Measured SNR" stroke="#65d692" strokeWidth={2.4} dot={{ r: 3, fill: "#65d692", stroke: "#0a0b0a", strokeWidth: 2 }} /></LineChart></ResponsiveContainer></div> : <div className="operations-empty"><Info size={18} /><span>No measured observations in the selected history window.</span></div>}
        {data.length > 0 && <p className="operations-footnote">The measured–physics gap is the residual signal used by the quantile model. Hover a point for the elevation context.</p>}
      </SpotlightCard>
    </section>
  );
}
