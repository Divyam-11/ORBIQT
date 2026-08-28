"use client";

import { AlertTriangle, CheckCircle2, Database, FlaskConical, Info, Play, RefreshCw, Search, Shuffle, TimerReset } from "lucide-react";
import { useMemo, useState } from "react";
import { CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis, type TooltipContentProps } from "recharts";
import { useHistoricalValidation } from "@/hooks/useHistoricalValidation";
import { fetchModelInfo } from "@/lib/api/client";
import type { HistoricalPassRecord, ModelInfo } from "@/lib/api/types";
import { VALIDATION_FEATURES } from "@/lib/validation/model-metrics";
import { normalizeValidationReplay, pinnedRow, timingDelta, type ValidationReplay, type ValidationRow } from "@/lib/validation/derivations";
import { ApiError } from "@/lib/api/types";
import { useQuery } from "@tanstack/react-query";

function utc(value: string) { return new Date(value).toISOString().replace("T", " ").slice(0, 16) + " UTC"; }
function fmt(value: number, digits = 2) { return Number.isFinite(value) ? value.toFixed(digits) : "—"; }
function duration(ms: number) { const mins = Math.round(Math.abs(ms) / 60000); return `${mins} min${mins === 1 ? "" : "s"}`; }
// A paused ranker is a product state, not a failure: say so in the product's
// own words rather than surfacing the backend's feature-tuple mismatch.
const PAUSED_RANKER_MESSAGE = "The learned ranker is paused while it is retrained for the current satellite and station roster, so there are no model predictions to replay yet.";

function errorMessage(error: unknown) {
  if (error instanceof ApiError && error.code === "TRAINING_DATA_MISSING") return PAUSED_RANKER_MESSAGE;
  return error instanceof ApiError || error instanceof Error ? error.message : "The validation replay could not be loaded.";
}

function ReplayTooltip({ active, payload, label }: TooltipContentProps) {
  if (!active || !payload?.length) return null;
  const entries = payload.filter((entry) => entry.dataKey === "snr_db" || entry.dataKey === "predicted_rank");
  if (!entries.length) return null;
  const timeMs = Number(label);
  return <div className="validation-tooltip">
    <p className="validation-tooltip-time">{Number.isFinite(timeMs) ? utc(new Date(timeMs).toISOString()) : "Selected minute"}</p>
    {entries.map((entry) => {
      const isSnr = entry.dataKey === "snr_db";
      return <div className={`validation-tooltip-row ${isSnr ? "snr" : "rank"}`} key={String(entry.dataKey)}><span>{isSnr ? "Measured SNR" : "Model rank"}</span><b>{fmt(Number(entry.value), 3)}{isSnr ? " dB" : ""}</b></div>;
    })}
  </div>;
}

function ReplayChart({ replay, selected, onSelect }: { replay: ValidationReplay; selected: ValidationRow; onSelect: (row: ValidationRow) => void }) {
  const data = replay.rows.map((row) => ({ ...row, time: new Date(row.timestamp).getTime(), actual: row.is_best_actual ? row.snr_db : null, predicted: row.is_best_predicted ? row.predicted_rank : null }));
  return <div className="validation-chart" aria-label="Measured SNR and model rank over the historical pass">
    <div className="validation-plot"><ResponsiveContainer width="100%" height="100%"><ComposedChart data={data} margin={{ top: 16, right: 16, bottom: 6, left: 0 }} onClick={(event) => { const index = event?.activeTooltipIndex; if (typeof index === "number") onSelect(replay.rows[index]); }}>
      <CartesianGrid stroke="rgba(255,255,255,.08)" vertical={false} />
      <XAxis dataKey="time" type="number" domain={["dataMin", "dataMax"]} tickFormatter={(value) => new Date(value).toISOString().slice(11, 16)} stroke="#77776f" tick={{ fontSize: 10 }} />
      <YAxis yAxisId="snr" stroke="#9ec9ff" tick={{ fontSize: 10 }} width={42} tickFormatter={(value) => `${value} dB`} />
      <YAxis yAxisId="rank" orientation="right" stroke="#ffbd65" tick={{ fontSize: 10 }} width={46} />
      <Tooltip content={ReplayTooltip} />
      <Line yAxisId="snr" type="monotone" dataKey="snr_db" stroke="#9ec9ff" strokeWidth={2.2} dot={false} name="snr_db" />
      <Line yAxisId="rank" type="monotone" dataKey="predicted_rank" stroke="#f2791b" strokeWidth={2} dot={false} name="predicted_rank" />
      <Scatter yAxisId="snr" dataKey="actual" fill="#d9ebff" shape="circle" onClick={() => { const row = replay.rows.find((item) => item.is_best_actual); if (row) onSelect(row); }} />
      <Scatter yAxisId="rank" dataKey="predicted" fill="#f2791b" shape="diamond" onClick={() => onSelect(replay.predictedBest)} />
    </ComposedChart></ResponsiveContainer></div>
    <div className="validation-chart-legend"><span><i className="legend-blue" />Measured SNR</span><span><i className="legend-orange" />Model rank (ordinal)</span><span><i className="legend-dot" />Actual optimum</span><span><i className="legend-diamond" />Predicted optimum</span><span className="chart-selected">Pinned: {utc(selected.timestamp)}</span></div>
  </div>;
}

function MetricCards({ modelInfo }: { modelInfo?: ModelInfo }) {
  const metrics = modelInfo?.metrics;
  const formatMetric = (value: number | null | undefined, digits = 4) => value == null ? "—" : value.toFixed(digits);
  const passes = metrics?.passes ?? 0;
  const trainPasses = metrics?.train_passes ?? 0;
  const testPasses = metrics?.test_passes ?? passes;
  return <section className="validation-section" data-scroll-reveal>
    <div className="validation-section-head"><div><span className="eyebrow">PUBLISHED EVIDENCE</span><h2>Model-level performance.</h2></div><span className="source-note"><Database size={13} /> {modelInfo?.model_version ?? "Loading model metadata"}</span></div>
    <div className="validation-metric-grid">
      <article className="validation-metric-card"><span>NDCG</span><strong>{formatMetric(metrics?.ndcg)}</strong><p>Did the model put genuinely strong minutes near the top?</p><small>Chronological blind-test average · 1.0 is ideal</small></article>
      <article className="validation-metric-card"><span>Kendall τ</span><strong>{formatMetric(metrics?.kendall_tau)}</strong><p>Did it sort the full pass in nearly the measured order?</p><small>Blind-test rank-order agreement · 1.0 is perfect</small></article>
      <article className="validation-metric-card split-card"><span>Dataset split</span><strong>{passes ? passes.toLocaleString() : "—"} test passes</strong><div className="split-bar"><i style={{ width: trainPasses + testPasses ? `${(trainPasses / (trainPasses + testPasses)) * 100}%` : "0%" }} /><b style={{ width: trainPasses + testPasses ? `${(testPasses / (trainPasses + testPasses)) * 100}%` : "0%" }} /></div><small>{trainPasses || "—"} training · {testPasses || "—"} blind test</small></article>
    </div>
    <p className="validation-static-note"><Info size={14} /> These metrics are served from the loaded pairwise-ranker metadata, not calculated from the selected pass.</p>
  </section>;
}

function LossSection({ replay, selected }: { replay: ValidationReplay; selected: ValidationRow }) {
  return <section className="validation-section" data-scroll-reveal>
    <div className="validation-section-head"><div><span className="eyebrow">LINK BUDGET EVIDENCE</span><h2>What shaped the signal?</h2></div><span className="source-note">Pinned minute: {utc(selected.timestamp)}</span></div>
    <div className="validation-loss-grid"><div className="validation-loss-chart"><div className="validation-plot"><ResponsiveContainer width="100%" height="100%"><LineChart data={replay.rows} margin={{ top: 12, right: 12, bottom: 6, left: 0 }}><CartesianGrid stroke="rgba(255,255,255,.07)" vertical={false} /><XAxis dataKey="timestamp" tickFormatter={(value) => new Date(value).toISOString().slice(11, 16)} stroke="#77776f" tick={{ fontSize: 10 }} /><YAxis stroke="#77776f" tick={{ fontSize: 10 }} /><Tooltip labelFormatter={(value) => utc(String(value))} formatter={(value, name) => [fmt(Number(value), 2), name === "fspl_db" ? "Free-space loss (dB)" : "Atmospheric loss (dB)"]} contentStyle={{ background: "#151614", border: "1px solid rgba(255,255,255,.15)", borderRadius: 8 }} /><Line type="monotone" dataKey="fspl_db" stroke="#c4d7e9" dot={false} strokeWidth={2} /><Line type="monotone" dataKey="l_atm_db" stroke="#ffbd65" dot={false} strokeWidth={2} /></LineChart></ResponsiveContainer></div><div className="validation-chart-legend"><span><i className="legend-silver" />Free-space loss</span><span><i className="legend-orange" />Atmospheric loss</span></div></div><div className="validation-loss-detail"><div><span>FSPL</span><strong>{fmt(selected.fspl_db)} dB</strong><small>Distance-driven free-space path loss</small></div><div><span>Atmospheric loss</span><strong>{fmt(selected.l_atm_db)} dB</strong><small>Weather/atmospheric attenuation term</small></div><p>These are physical loss terms in the historical row, not a complete link-budget or transmission-success probability.</p></div></div>
  </section>;
}

function FeatureReference({ selected }: { selected: HistoricalPassRecord }) {
  return <section className="validation-section" data-scroll-reveal><div className="validation-section-head"><div><span className="eyebrow">MODEL INPUTS</span><h2>Six signals the ranker uses.</h2></div></div><div className="validation-feature-grid">{VALIDATION_FEATURES.map(([field, label, unit, range, role]) => <article key={field}><div><strong>{label}</strong><code>{field}</code></div><b>{fmt(Number(selected[field as keyof HistoricalPassRecord]))} <small>{unit}</small></b><span>{role}</span><small>Observed: {range}</small></article>)}</div><div className="validation-unused"><Info size={15} /><span><strong>Computed, not model inputs:</strong> <code>cloud_cover</code>, <code>rain_rate_delta</code>, and <code>elevation_vs_range</code> are retained for inspection but are not fed to the six-feature ranker.</span></div></section>;
}

function EvidenceTable({ replay, selected, onSelect }: { replay: ValidationReplay; selected: ValidationRow; onSelect: (row: ValidationRow) => void }) {
  return <section className="validation-section" data-scroll-reveal><div className="validation-section-head"><div><span className="eyebrow">MINUTE EVIDENCE</span><h2>Inspect every scored sample.</h2></div><span className="source-note">{replay.rows.length} chronological records</span></div><div className="validation-table-wrap"><table><thead><tr><th>Time UTC</th><th>Measured SNR</th><th>Model rank</th><th>Range</th><th>Elevation</th><th>Losses</th><th>Marker</th></tr></thead><tbody>{replay.rows.map((row) => <tr key={row.timestamp} className={selected.timestamp === row.timestamp ? "is-selected" : undefined} onClick={() => onSelect(row)}><td>{utc(row.timestamp)}</td><td>{fmt(row.snr_db)} dB</td><td>{fmt(row.predicted_rank, 3)}</td><td>{fmt(row.slant_range_km)} km</td><td>{fmt(row.elevation_deg)}°</td><td>{fmt(row.fspl_db)} / {fmt(row.l_atm_db)} dB</td><td>{row.is_best_actual && row.is_best_predicted ? <b className="marker-both">Actual + predicted</b> : row.is_best_actual ? <b className="marker-actual">Measured optimum</b> : row.is_best_predicted ? <b className="marker-predicted">Model optimum</b> : <span>—</span>}</td></tr>)}</tbody></table></div></section>;
}

export default function ValidationPageClient() {
  const { replay, random, randomLoading } = useHistoricalValidation();
  const modelInfo = useQuery({ queryKey: ["model-info"], queryFn: ({ signal }) => fetchModelInfo(signal), staleTime: Infinity });
  const [draft, setDraft] = useState(() => typeof window === "undefined" ? "" : new URLSearchParams(window.location.search).get("pass_id") ?? "");
  const [result, setResult] = useState<ValidationReplay | null>(null);
  const [selectedTimestamp, setSelectedTimestamp] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [integrityError, setIntegrityError] = useState<string | null>(null);
  const selected = result ? pinnedRow(result, selectedTimestamp) : null;
  const delta = result ? timingDelta(result) : null;
  const run = async (passId?: string) => { setLoading(true); setError(null); setIntegrityError(null); try { const response = passId ? await replay(passId) : await random(); const normalized = normalizeValidationReplay(response); setResult(normalized); setSelectedTimestamp(normalized.predictedBest.timestamp); if (passId) window.history.replaceState({}, "", `/validation?pass_id=${encodeURIComponent(passId)}`); else window.history.replaceState({}, "", `/validation?pass_id=${encodeURIComponent(normalized.pass_id)}`); } catch (cause) { const message = errorMessage(cause); if (message.includes("exactly one") || message.includes("timestamp") || message.includes("mixed")) setIntegrityError(message); else setError(message); } finally { setLoading(false); } };
  const status = useMemo(() => !result ? null : result.is_test_set ? { label: "Blind test", detail: "Held out from training", className: "is-blind" } : { label: "Training data", detail: "Not independent evidence", className: "is-training" }, [result]);
  return <main className="orbiqt-page validation-page"><div className="site-shell validation-main">
    <div className="validation-context"><FlaskConical size={16} /><span>Historical model evaluation</span><b>{modelInfo.data?.metrics.test_passes ?? "—"} blind-test passes · minute-sampled</b><span className="validation-context-status"><i /> {modelInfo.data?.status === "loaded" ? "Pairwise ranker loaded" : "Model metadata"}</span></div>
    <header className="validation-heading" data-scroll-reveal><div className="validation-title-row"><div><span className="eyebrow">MODEL VALIDATION</span><h1>Compare prediction with truth<span className="dot">.</span></h1><p>Replay a historical pass and compare the model’s top-ranked minute with measured SNR.</p></div><span className="validation-title-note">Historical evidence workspace</span></div><form className="validation-selector" onSubmit={(event) => { event.preventDefault(); const id = draft.trim(); if (id) run(id); else setError("Enter a historical pass ID."); }}><label htmlFor="validation-pass-id">Historical pass</label><div className="validation-input-row"><Search size={16} /><input id="validation-pass-id" value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="e.g. 25544_kmitl_1" /><button type="submit" disabled={loading || randomLoading}><Play size={14} /> Replay</button></div><button className="validation-random" type="button" onClick={() => run()} disabled={loading || randomLoading}><Shuffle size={14} /> Draw random blind-test pass</button><small>Direct lookup is useful for inspection; only the returned split badge determines whether evidence is held out.</small></form></header>
    {(error || integrityError) && <div className="validation-alert" role="alert"><AlertTriangle size={17} /><span>{integrityError ?? error}</span><button type="button" onClick={() => run()} disabled={loading}><RefreshCw size={14} /> Retry random</button></div>}
    {!result && !loading && <div className="validation-empty" data-scroll-reveal><TimerReset size={30} /><div><h2>Replay a real pass to begin.</h2><p>The published metrics remain visible below. Choose a random blind-test pass or enter a historical pass ID to see the minute-level comparison.</p></div></div>}
    {loading && <div className="validation-loading" aria-live="polite"><RefreshCw size={18} /> Loading historical replay…</div>}
    {result && selected && delta && status && <><section className="validation-verdict" data-scroll-reveal><div><span>Pass</span><strong>#{result.pass_id}</strong><small>{result.rows.length} scored minutes</small></div><div className={`validation-split ${status.className}`}><span>Evidence split</span><strong>{status.label}</strong><small>{status.detail}</small></div><div><span>Top-minute error</span><strong>{delta.absoluteSampleDelta === 0 ? "Exact match" : `${delta.absoluteSampleDelta} sample${delta.absoluteSampleDelta === 1 ? "" : "s"}`}</strong><small>{delta.absoluteSampleDelta === 0 ? "Same measured minute" : `${delta.direction} · ${duration(delta.absoluteElapsedMs)} apart`}</small></div><div><span>SNR opportunity gap</span><strong>{fmt(result.actualBest.snr_db - result.predictedBest.snr_db)} dB</strong><small>Actual optimum minus predicted-minute SNR</small></div></section><section className="validation-workspace" data-scroll-reveal><div className="validation-panel validation-chart-panel"><div className="validation-panel-head"><div><span className="eyebrow">HISTORICAL REPLAY</span><h2>Measured truth vs model rank.</h2></div><span>All times UTC · separate scales</span></div><ReplayChart replay={result} selected={selected} onSelect={(row) => setSelectedTimestamp(row.timestamp)} /><p className="validation-chart-note">Blue is measured SNR ground truth. Orange is the learned ordinal rank, not SNR; different peaks are model misses, quantified above.</p></div><aside className="validation-panel validation-detail-panel"><div className="validation-panel-head"><div><span className="eyebrow">PINNED MINUTE</span><h2>{utc(selected.timestamp)}</h2></div><CheckCircle2 size={18} className={selected.is_best_actual && selected.is_best_predicted ? "is-match" : ""} /></div><div className="validation-best-card actual"><span>Measured optimum</span><strong>{fmt(result.actualBest.snr_db)} dB SNR</strong><small>{utc(result.actualBest.timestamp)}</small><button type="button" onClick={() => setSelectedTimestamp(result.actualBest.timestamp)}>Jump to actual best</button></div><div className="validation-best-card predicted"><span>Model’s top rank</span><strong>{fmt(result.predictedBest.predicted_rank, 3)}</strong><small>{utc(result.predictedBest.timestamp)} · highest ordinal score</small><button type="button" onClick={() => setSelectedTimestamp(result.predictedBest.timestamp)}>Jump to predicted best</button></div><div className="validation-selected-values"><span>Selected row</span><b>{fmt(selected.snr_db)} dB SNR · rank {fmt(selected.predicted_rank, 3)}</b><small>{fmt(selected.elevation_deg)}° elevation · {fmt(selected.slant_range_km)} km range</small></div></aside></section></>}
    {result && selected && <><MetricCards modelInfo={modelInfo.data} /><LossSection replay={result} selected={selected} /><FeatureReference selected={selected} /><EvidenceTable replay={result} selected={selected} onSelect={(row) => setSelectedTimestamp(row.timestamp)} /></>}
    {!result && <MetricCards modelInfo={modelInfo.data} />}
    <footer className="validation-footer">Historical replay source: <code>POST /simulate-test-pass</code> · Published metrics: <code>GET /model-info</code> · All times UTC.</footer>
  </div></main>;
}
