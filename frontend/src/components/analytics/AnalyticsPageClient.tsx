"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import {
  Check,
  Clipboard,
  Download,
  Gauge,
  Info,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TimerReset,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useEffect, useState } from "react";

import AsyncState from "@/components/shared/AsyncState";
import ProvenanceBadge, { provenanceSourceName } from "@/components/shared/ProvenanceBadge";
import MissionContextBar from "@/components/mission/MissionContextBar";
import SpecularButton from "@/components/SpecularButton";
import SpotlightCard from "@/components/SpotlightCard";
import { refreshTles, simulatePass } from "@/lib/api/client";
import { ApiError, isWindowAvailable } from "@/lib/api/types";
import type { LinkBudgetConfig, PassMinute, PredictionProvenance, SimulatePassResponse, WindowResult } from "@/lib/api/types";
import {
  FEATURE_META,
  PAYLOADS,
  buildScheduleExport,
  defaultPayloadKey,
  meanWindowRank,
  parseResponseSatellite,
  passBounds,
  windowEndOffset,
  type PayloadKey,
} from "@/lib/analytics/derivations";
import { formatDuration, formatLocal, formatNumber, formatSigned, formatUtc } from "@/lib/analytics/formatters";
import { missionConfigKey } from "@/lib/mission/config";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";

type ChartView = "geometry" | "signal";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.message === "Could not find an upcoming pass.") return "No pass above 10° was found in the next two days. Try another satellite or ground station.";
    if (error.message === "Model not loaded. Train the AI model first.") return "The ranking model is not available on this backend yet.";
    return error.message;
  }
  return "The analytics engine returned an unexpected error. Please try again.";
}

function Metric({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <div className="analytics-metric">
      <span>{label}</span>
      <strong>{value}</strong>
      {detail && <small>{detail}</small>}
    </div>
  );
}

function RunPanel({
  config,
  hydrated,
  isRunning,
  isStale,
  onRun,
}: {
  config: LinkBudgetConfig;
  hydrated: boolean;
  isRunning: boolean;
  isStale: boolean;
  onRun: () => void;
}) {
  return (
    <SpotlightCard className="analytics-run-panel" spotlightColor="rgba(242, 121, 27, 0.17)">
      <div className="run-panel-top">
        <div>
          <span className="run-panel-kicker"><Gauge size={15} /> ANALYSIS INPUT</span>
          <h2>Model the next usable pass.</h2>
        </div>
        <span className="run-panel-status"><i /> {isStale ? "Configuration changed" : "Ready to run"}</span>
      </div>
      <div className="run-config-grid">
        <Metric label="Satellite" value={config.satellite_name} />
        <Metric label="Ground station" value={`${formatNumber(config.lat, 3)}°, ${formatNumber(config.lon, 3)}°`} />
        <Metric label="Link" value={`${formatNumber(config.freq_ghz, 2)} GHz`} detail={`${formatNumber(config.eirp_dbw, 1)} dBW EIRP`} />
      </div>
      <div className="run-panel-bottom">
        <p>Runs the next-pass solver, physical model, ranker, payload optimiser, and SHAP receipt.</p>
        <SpecularButton
          type="button"
          size="sm"
          className="hero-specular analytics-run-button"
          disabled={!hydrated || isRunning}
          onClick={onRun}
        >
          {isRunning ? <><RefreshCw className="spin" size={15} /> Running</> : <><Play size={15} fill="currentColor" /> Run analysis</>}
        </SpecularButton>
      </div>
    </SpotlightCard>
  );
}

function PassMetadataStrip({ result, config, mounted, runAt }: { result: SimulatePassResponse; config: LinkBudgetConfig; mounted: boolean; runAt: string }) {
  const bounds = passBounds(result.pass_data);
  const satellite = parseResponseSatellite(result.pass_id, config.satellite_name);
  return (
    <section className="analytics-metadata-grid" aria-label="Analysis result metadata">
      <Metric label="Satellite" value={satellite} detail={result.pass_id} />
      <Metric label="Pass span" value={formatDuration(bounds.duration)} detail={`${formatUtc(bounds.start)} UTC → ${formatUtc(bounds.end)} UTC`} />
      <Metric label="Best minute" value={`Offset ${result.best_time_instance.minute_offset}`} detail={`${formatUtc(result.best_time_instance.timestamp)} UTC · ${formatNumber(result.best_time_instance.rank_score, 3)} ordinal score`} />
      <Metric label="Engine latency" value={`${formatNumber(result.latency_ms, 0)} ms`} detail={`Generated ${formatLocal(runAt, mounted)}`} />
    </section>
  );
}

function featureProvenance(name: string, provenance: PredictionProvenance) {
  if (name === "rain_rate_mmh" || name === "humidity" || name === "cloud_cover") return provenance.weather;
  if (name === "f107_flux" || name === "k_index") return provenance.space_weather;
  return provenance.tle;
}

function CapacityEstimate({ result }: { result: SimulatePassResponse }) {
  const estimate = result.capacity_estimate;
  if (!estimate) return null;
  return <section className="capacity-estimate-strip" aria-label="Physical pass estimate"><div><span>DELIVERABLE THIS PASS</span><strong>{formatNumber(estimate.p50_mb, 0)} MB expected</strong></div><div><span>CONSERVATIVE</span><b>{formatNumber(estimate.p10_mb, 0)} MB</b></div><div><span>UPSIDE</span><b>{formatNumber(estimate.p90_mb, 0)} MB</b></div><div><span>RANKING ENGINE</span><b>{result.model_version ?? "physics-fallback"}</b></div></section>;
}

function PassProfileChart({
  data,
  bestMinute,
  selectedWindow,
  view,
  onViewChange,
  bandwidthAssumption,
}: {
  data: PassMinute[];
  bestMinute: number;
  selectedWindow?: WindowResult;
  view: ChartView;
  onViewChange: (view: ChartView) => void;
  bandwidthAssumption: string | null;
}) {
  const windowEnd = selectedWindow ? windowEndOffset(selectedWindow) : undefined;
  const chartData = data.map((minute) => ({ ...minute, minute_offset: Number(minute.minute_offset) }));
  return (
    <section className="analytics-chart-section" data-scroll-reveal="up" aria-labelledby="pass-profile-title">
      <div className="analytics-section-heading chart-heading">
        <div><div className="eyebrow">PASS PROFILE</div><h2 id="pass-profile-title">Read the pass as it unfolds<span className="dot">.</span></h2></div>
        <div className="chart-view-toggle" role="tablist" aria-label="Chart series">
          <button className={view === "geometry" ? "active" : ""} type="button" role="tab" aria-selected={view === "geometry"} onClick={() => onViewChange("geometry")}>Geometry + weather</button>
          <button className={view === "signal" ? "active" : ""} type="button" role="tab" aria-selected={view === "signal"} onClick={() => onViewChange("signal")}>Signal + rank</button>
        </div>
      </div>
      <SpotlightCard className="analytics-chart-card" spotlightColor="rgba(242, 121, 27, 0.1)">
        <div className="chart-legend-note"><span><i className="legend-dot legend-orange" /> Best minute</span><span><i className="legend-band" /> Selected window</span><span><Info size={14} /> Hover a minute for all features</span></div>
        <div className="analytics-chart-wrap">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData} margin={{ top: 18, right: 12, left: -10, bottom: 4 }}>
              <CartesianGrid stroke="rgba(255,255,255,0.08)" strokeDasharray="3 5" vertical={false} />
              <XAxis dataKey="minute_offset" type="number" domain={[0, "dataMax"]} allowDecimals={false} tick={{ fill: "#9b9a93", fontSize: 11 }} tickLine={false} axisLine={{ stroke: "rgba(255,255,255,0.12)" }} label={{ value: "Minute offset", position: "insideBottomRight", fill: "#77776f", fontSize: 11, offset: -2 }} />
              <YAxis yAxisId="left" tick={{ fill: "#9b9a93", fontSize: 11 }} tickLine={false} axisLine={false} width={42} />
              <YAxis yAxisId="right" orientation="right" tick={{ fill: "#9b9a93", fontSize: 11 }} tickLine={false} axisLine={false} width={46} />
              <Tooltip
                cursor={{ stroke: "rgba(242,121,27,0.5)", strokeDasharray: "4 4" }}
                labelFormatter={(label) => `Minute offset ${label}`}
                formatter={(value, name) => [formatNumber(Number(value), 2), name]}
                contentStyle={{ background: "#131412", border: "1px solid rgba(255,255,255,0.14)", borderRadius: 10, color: "#f5f3ee", fontSize: 12 }}
                labelStyle={{ color: "#f2791b", marginBottom: 6 }}
              />
              <Legend wrapperStyle={{ color: "#9b9a93", fontSize: 11, paddingTop: 10 }} />
              {selectedWindow && windowEnd !== undefined && <ReferenceArea yAxisId="left" x1={selectedWindow.start_minute_offset} x2={windowEnd} fill="#f2791b" fillOpacity={0.1} strokeOpacity={0} />}
              <ReferenceLine x={bestMinute} stroke="#f2791b" strokeDasharray="5 5" label={{ value: "BEST", fill: "#f2791b", fontSize: 10, position: "insideTop" }} />
              {view === "geometry" ? (
                <>
                  <Line yAxisId="left" type="monotone" dataKey="elevation_deg" name="Elevation (°)" stroke="#f5f3ee" strokeWidth={2.4} dot={false} activeDot={{ r: 4, fill: "#f2791b", stroke: "#f5f3ee", strokeWidth: 2 }} />
                  <Line yAxisId="right" type="monotone" dataKey="rain_rate_mmh" name="Rain rate (mm/h)" stroke="#ffbd65" strokeWidth={1.8} dot={false} activeDot={{ r: 3, fill: "#ffbd65", stroke: "#131412" }} />
                </>
              ) : (
                <>
                  <Line yAxisId="left" type="monotone" dataKey="snr_db" name="SNR (dB)" stroke="#65d692" strokeWidth={2.4} dot={false} activeDot={{ r: 4, fill: "#65d692", stroke: "#f5f3ee", strokeWidth: 2 }} />
                  <Line yAxisId="right" type="monotone" dataKey="rank_score" name="Rank score (ordinal)" stroke="#f2791b" strokeWidth={2} dot={false} activeDot={{ r: 4, fill: "#f2791b", stroke: "#f5f3ee", strokeWidth: 2 }} />
                </>
              )}
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="chart-footnote">Rank score is an unbounded ordinal model output. It is not a probability and is not comparable with live-orbit SNR.{bandwidthAssumption && <> <span className="chart-assumption-note">SNR and capacity use an assumption-based bandwidth: {bandwidthAssumption}</span></>}</p>
      </SpotlightCard>
    </section>
  );
}

function PayloadWindowGrid({
  result,
  selected,
  onSelect,
}: {
  result: SimulatePassResponse;
  selected: PayloadKey | null;
  onSelect: (key: PayloadKey) => void;
}) {
  const bounds = passBounds(result.pass_data);
  return (
    <section className="analytics-payload-section" data-scroll-reveal="up" aria-labelledby="payload-window-title">
      <div className="analytics-section-heading"><div><div className="eyebrow">PAYLOAD WINDOWS</div><h2 id="payload-window-title">Choose what the pass can carry<span className="dot">.</span></h2></div><span className="section-aside">Scores are summed within each duration</span></div>
      <div className="payload-window-grid">
        {PAYLOADS.map((payload) => {
          const window = result.payload_windows[payload.key];
          const available = isWindowAvailable(window);
          const mean = available ? meanWindowRank(result.pass_data, window) : null;
          const endOffset = available ? windowEndOffset(window) : null;
          return (
            <button
              type="button"
              className={`payload-window-card ${selected === payload.key ? "is-selected" : ""} ${!available ? "is-unavailable" : ""}`}
              key={payload.key}
              disabled={!available}
              onClick={() => onSelect(payload.key)}
              aria-pressed={selected === payload.key}
            >
              <div className="payload-card-top"><span className="payload-code">{payload.shortLabel}</span><span className="payload-duration">{formatDuration(payload.duration)}</span>{selected === payload.key && <Check size={17} aria-hidden="true" />}</div>
              <h3>{payload.label}</h3>
              <p>{payload.description}</p>
              {available ? (
                <div className="payload-card-details">
                  <span><small>START</small><b>+{window.start_minute_offset} min</b></span>
                  <span><small>END</small><b>+{endOffset} min</b></span>
                  <span><small>UTC</small><b>{formatUtc(window.start_timestamp)}</b></span>
                  <span><small>WINDOW SCORE</small><b>{formatNumber(window.window_score, 3)}</b></span>
                  <span><small>MEAN RANK</small><b>{formatNumber(mean, 3)}</b></span>
                </div>
              ) : (
                <div className="payload-unavailable"><span>Unavailable for this pass</span><small>{"error" in window ? window.error : `Pass is only ${bounds.duration} minutes long.`}</small></div>
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
}

function ShapReceipt({ result }: { result: SimulatePassResponse }) {
  if (!result.shap_receipt) {
    return <section className="analytics-shap-section" data-scroll-reveal="up" aria-label="SHAP receipt unavailable"><SpotlightCard className="shap-receipt-card" spotlightColor="rgba(242, 121, 27, 0.12)"><div className="shap-card-heading"><div><div className="eyebrow">EXPLAINABILITY PAUSED</div><h2>SHAP receipt unavailable.</h2><p>The learned ranker is paused while the model is retrained for the current satellite and station roster.</p></div><Info size={18} /></div></SpotlightCard></section>;
  }
  const receipt = result.shap_receipt;
  const contributions = [...receipt.additive_contributions].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
  const maxAbs = Math.max(...contributions.map((item) => Math.abs(item.contribution)), 0.0001);
  const finalScore = result.best_time_instance.rank_score;
  const contributionSum = receipt.additive_contributions.reduce((sum, item) => sum + item.contribution, 0);
  const receiptTotal = receipt.base_value + contributionSum;
  const residual = finalScore - receiptTotal;
  return (
    <section className="analytics-shap-section" data-scroll-reveal="up" aria-labelledby="shap-title">
      <div className="analytics-section-heading"><div><div className="eyebrow">EXPLAINABLE DECISION</div><h2 id="shap-title">Show me why this minute won<span className="dot">.</span></h2></div><span className="section-aside"><ShieldCheck size={15} /> SHAP receipt</span></div>
      <div className="shap-layout">
        <SpotlightCard className="shap-bars-card" spotlightColor="rgba(242, 121, 27, 0.12)">
          <div className="shap-card-heading"><div><h3>Feature contribution</h3><p>Sorted by absolute influence on the best-minute rank.</p></div><span className="shap-scale">− lower <i /> higher +</span></div>
          <div className="shap-bars" role="list" aria-label="SHAP feature contributions">
            {contributions.map((item) => {
              const meta = FEATURE_META[item.name] ?? { label: item.name, unit: "" };
              const inputSource = featureProvenance(item.name, result.provenance);
              const width = `${Math.max(4, (Math.abs(item.contribution) / maxAbs) * 48)}%`;
              return (
                <div className={`shap-row ${item.contribution >= 0 ? "is-positive" : "is-negative"}`} role="listitem" key={item.name}>
                  <div className="shap-row-label"><b>{meta.label}</b><span title={inputSource.detail ?? `Retrieved ${inputSource.retrieved_at}`}>{formatNumber(item.actual_value, 2)} {meta.unit} · {provenanceSourceName(inputSource.source)}{inputSource.degraded ? " · fallback" : ""}</span></div>
                  <div className="shap-axis"><span className="shap-zero" /><span className="shap-bar" style={{ width, [item.contribution >= 0 ? "marginLeft" : "marginRight"]: "50%" }} /></div>
                  <strong>{formatSigned(item.contribution, 3)}</strong>
                </div>
              );
            })}
          </div>
        </SpotlightCard>
        <SpotlightCard className="shap-receipt-card" spotlightColor="rgba(101, 214, 146, 0.09)">
          <div className="shap-card-heading"><div><h3>The additivity receipt</h3><p>Every driver reconciles to the model score.</p></div><Sparkles size={18} color="#f2791b" aria-hidden="true" /></div>
          <div className="receipt-equation">
            <div><small>BASE VALUE</small><b>{formatNumber(receipt.base_value, 4)}</b></div>
            <span>+</span>
            <div><small>FEATURE EFFECTS</small><b>{formatSigned(contributionSum, 4)}</b></div>
            <span>=</span>
            <div className="receipt-final"><small>BEST RANK SCORE</small><b>{formatNumber(finalScore, 4)}</b></div>
          </div>
          <div className={`receipt-check ${Math.abs(residual) < 0.02 ? "is-ok" : "is-warning"}`}>
            {Math.abs(residual) < 0.02 ? <Check size={15} /> : <Info size={15} />}
            {Math.abs(residual) < 0.02 ? "Receipt reconciles within rounding tolerance." : `Rounding residual ${formatNumber(residual, 4)}.`}
          </div>
          <p className="receipt-note">The score is ordinal: it ranks minutes within this pass and does not represent a probability.</p>
        </SpotlightCard>
      </div>
    </section>
  );
}

function AiNarrative({ explanation, status, provider }: { explanation?: string; status?: "received" | "failed" | "skipped"; provider?: string }) {
  const resolvedStatus = status ?? (explanation?.startsWith("Explanation generation failed:") ? "failed" : explanation ? "received" : "skipped");
  const isUnavailable = resolvedStatus === "failed";
  const isSkipped = resolvedStatus === "skipped" || !explanation;
  const isQuotaLimited = isUnavailable && /(429|quota|rate limit)/i.test(explanation ?? "");
  const providerLabel = provider ?? "Gemini";
  return (
    <section className="analytics-narrative" data-scroll-reveal="up" aria-labelledby="narrative-title">
      <div className="analytics-section-heading"><div><div className="eyebrow">LLM EXPLANATION</div><h2 id="narrative-title">Why this minute won<span className="dot">.</span></h2></div><span className={`section-aside ${isUnavailable ? "narrative-status-error" : ""}`}>{isUnavailable || isSkipped ? <Info size={15} /> : <Sparkles size={15} />} {isUnavailable ? "Unavailable" : isSkipped ? "Not configured" : `${providerLabel} · AI-generated`}</span></div>
      <SpotlightCard className={`narrative-card ${isUnavailable ? "narrative-card-error" : ""}`} spotlightColor="rgba(242, 121, 27, 0.1)">
        {isUnavailable ? (
          <div className="narrative-error" role="status">
            <Info size={18} aria-hidden="true" />
            <div><strong>AI narrative unavailable right now.</strong><p>{isQuotaLimited ? "Gemini has reached its request quota." : "Gemini could not generate the narrative for this run."} The numeric SHAP receipt above is still available and remains the source of truth for this analysis.</p></div>
          </div>
        ) : isSkipped ? (
          <div className="narrative-error" role="status">
            <Info size={18} aria-hidden="true" />
            <div><strong>Gemini narrative is not configured.</strong><p>Add a server-side <code>GEMINI_API_KEY</code> and restart the backend. The numeric SHAP receipt above remains available.</p></div>
          </div>
        ) : <><div className="narrative-disclaimer">Generated by {providerLabel} from the SHAP values above. Treat this as supporting context, not a replacement for the numeric receipt.</div><div className="markdown-content"><ReactMarkdown>{explanation}</ReactMarkdown></div></>}
      </SpotlightCard>
    </section>
  );
}

function ScheduleActions({ result, config, selected }: { result: SimulatePassResponse; config: LinkBudgetConfig; selected: PayloadKey | null }) {
  const [copied, setCopied] = useState(false);
  const schedule = selected ? buildScheduleExport(result, config, selected) : null;
  if (!schedule) return null;
  const copy = async () => {
    await navigator.clipboard.writeText(JSON.stringify(schedule, null, 2));
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };
  const download = () => {
    const blob = new Blob([JSON.stringify(schedule, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `orbiqt-${schedule.payload_key}-${schedule.start_utc.replaceAll(":", "-")}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  };
  return (
    <section className="analytics-actions" data-scroll-reveal="up" aria-label="Schedule actions">
      <div><div className="eyebrow">OPERATOR HANDOFF</div><h2>Take the selected window with you<span className="dot">.</span></h2><p>Copy a concise schedule or download the full configuration and score receipt.</p></div>
      <div className="analytics-action-buttons">
        <button className="secondary-action" type="button" onClick={copy}>{copied ? <Check size={16} /> : <Clipboard size={16} />}{copied ? "Copied" : "Copy schedule"}</button>
        <button className="secondary-action" type="button" onClick={download}><Download size={16} /> Download JSON</button>
      </div>
    </section>
  );
}

function LoadedAnalysis({ result, config, mounted, runAt, initialPayload }: { result: SimulatePassResponse; config: LinkBudgetConfig; mounted: boolean; runAt: string; initialPayload?: PayloadKey | null }) {
  const [selectedPayload, setSelectedPayload] = useState<PayloadKey | null>(() => initialPayload && isWindowAvailable(result.payload_windows[initialPayload]) ? initialPayload : defaultPayloadKey(result));
  const [view, setView] = useState<ChartView>("geometry");
  useEffect(() => {
    if (initialPayload && isWindowAvailable(result.payload_windows[initialPayload])) window.setTimeout(() => setSelectedPayload(initialPayload), 0);
  }, [initialPayload, result]);
  const selectedWindow = selectedPayload ? result.payload_windows[selectedPayload] : undefined;
  const availableWindow = selectedWindow && isWindowAvailable(selectedWindow) ? selectedWindow : undefined;
  return (
    <div className="analytics-results">
      <PassMetadataStrip result={result} config={config} mounted={mounted} runAt={runAt} />
      <ProvenanceBadge provenance={result.provenance} />
      <CapacityEstimate result={result} />
      <PassProfileChart data={result.pass_data} bestMinute={result.best_time_instance.minute_offset} selectedWindow={availableWindow} view={view} onViewChange={setView} bandwidthAssumption={result.provenance.catalog.bandwidth_assumption} />
      <PayloadWindowGrid result={result} selected={selectedPayload} onSelect={setSelectedPayload} />
      <ShapReceipt result={result} />
      <AiNarrative explanation={result.shap_receipt?.llm_explanation} status={result.shap_receipt?.llm_status} provider={result.shap_receipt?.llm_provider} />
      <ScheduleActions result={result} config={config} selected={selectedPayload} />
    </div>
  );
}

export default function AnalyticsPageClient() {
  const { config, hydrated } = useMissionConfig();
  const queryClient = useQueryClient();
  const [result, setResult] = useState<SimulatePassResponse | null>(null);
  const [runConfigKey, setRunConfigKey] = useState<string | null>(null);
  const [runError, setRunError] = useState("");
  const [needsTleRefresh, setNeedsTleRefresh] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [runAt, setRunAt] = useState("");
  const [requestedPayload, setRequestedPayload] = useState<PayloadKey | null>(null);
  const currentConfigKey = missionConfigKey(config);
  const isStale = Boolean(result && runConfigKey && runConfigKey !== currentConfigKey);

  useEffect(() => {
    const timer = window.setTimeout(() => setMounted(true), 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const payload = new URLSearchParams(window.location.search).get("payload");
    if (payload === "telemetry_1min" || payload === "imagery_3min" || payload === "sar_5min") window.setTimeout(() => setRequestedPayload(payload), 0);
  }, []);

  useEffect(() => {
    const cachedResult = queryClient.getQueryData<SimulatePassResponse>(["simulate-pass", currentConfigKey]);
    if (!cachedResult) return;
    window.setTimeout(() => {
      setResult(cachedResult);
      setRunConfigKey(currentConfigKey);
      setRunAt(new Date().toISOString());
    }, 0);
  }, [currentConfigKey, queryClient]);

  const runAnalysis = async (refreshBefore = false) => {
    const requestedConfig = { ...config };
    const requestedKey = missionConfigKey(requestedConfig);
    setIsRunning(true);
    setRunError("");
    setNeedsTleRefresh(false);
    try {
      if (refreshBefore) {
        await refreshTles();
        queryClient.removeQueries({ queryKey: ["simulate-pass", requestedKey] });
      }
      const nextResult = await queryClient.fetchQuery({
        queryKey: ["simulate-pass", requestedKey],
        queryFn: ({ signal }) => simulatePass(requestedConfig, signal),
        staleTime: 1000 * 60 * 10,
      });
      setResult(nextResult);
      setRunConfigKey(requestedKey);
      setRunAt(new Date().toISOString());
    } catch (error) {
      const tleExpired = error instanceof ApiError && error.code === "TLE_EXPIRED";
      setNeedsTleRefresh(tleExpired);
      if (tleExpired) {
        setResult(null);
        setRunConfigKey(null);
        setRunAt("");
      }
      setRunError(errorMessage(error));
    } finally {
      setIsRunning(false);
    }
  };

  const retryAnalysis = () => { void runAnalysis(needsTleRefresh); };

  return (
    <div className="orbiqt-page analytics-page">
      <main id="analytics" className="analytics-main">
        <MissionContextBar />
        <section className="analytics-hero site-shell" data-scroll-reveal="up" aria-labelledby="analytics-page-title">
          <div className="analytics-hero-copy" data-scroll-reveal="left">
            <div className="eyebrow">PASS ANALYTICS</div>
            <h1 id="analytics-page-title" className="display">Pass analytics<span className="dot">.</span></h1>
            <p><strong>Find the strongest moment to transmit.</strong> Model the next pass, compare payload windows, and inspect the factors behind the model’s decision.</p>
          </div>
          <div data-scroll-reveal="right"><RunPanel config={config} hydrated={hydrated} isRunning={isRunning} isStale={isStale} onRun={() => { void runAnalysis(); }} /></div>
        </section>

        <div className="site-shell analytics-content">
          {runError && (
            <div className="analytics-inline-error" role="alert"><Info size={17} /><span>{runError}</span><button type="button" onClick={retryAnalysis}><RefreshCw size={15} /> {needsTleRefresh ? "Refresh TLE and retry" : "Retry"}</button></div>
          )}
          {isRunning && <AsyncState tone="loading" icon={<RefreshCw className="spin" size={20} />} title="Solving the next pass" body="Fetching the physical context, ranking every minute, and preparing the explainability receipt." />}
          {!isRunning && !result && !runError && <AsyncState icon={<TimerReset size={21} />} title="No analysis run yet" body="Apply a mission configuration, then run an analysis to see the next pass and its best transmission windows." action={<button className="secondary-action" type="button" onClick={() => { void runAnalysis(); }}><Play size={15} /> Run the first analysis</button>} />}
          {!isRunning && !result && runError && <AsyncState tone="error" icon={<Info size={21} />} title="Analysis unavailable" body={runError} action={<button className="secondary-action" type="button" onClick={retryAnalysis}><RefreshCw size={15} /> {needsTleRefresh ? "Refresh TLE and retry" : "Try again"}</button>} />}
          {!isRunning && result && <LoadedAnalysis key={runConfigKey ?? result.pass_id} result={result} config={config} mounted={mounted} runAt={runAt} initialPayload={requestedPayload} />}
        </div>
        <footer className="analytics-footer site-shell"><span className="analytics-footer-logo">ORBIQT</span><span>Predicting connections. Powering missions.</span><Link href="/#cta">Book a Demo <span aria-hidden="true">→</span></Link></footer>
      </main>
    </div>
  );
}
