"use client";

import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  BrainCircuit,
  Check,
  CheckCircle2,
  Clock3,
  Filter,
  Gauge,
  Info,
  Radio,
  Satellite,
  ShieldCheck,
  Sparkles,
  Target,
  TimerReset,
  XCircle,
} from "lucide-react";
import ReactMarkdown from "react-markdown";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import MissionContextBar from "@/components/mission/MissionContextBar";
import ProvenanceBadge, { provenanceSourceName } from "@/components/shared/ProvenanceBadge";
import SpotlightCard from "@/components/SpotlightCard";
import { isWindowAvailable } from "@/lib/api/types";
import { FEATURE_META } from "@/lib/analytics/derivations";
import { formatLocal, formatNumber, formatSigned, formatUtc } from "@/lib/analytics/formatters";
import { buildFeatureInfluence, latencySummary, receiptValues } from "@/lib/inference/derivations";
import {
  getInferenceEvents,
  getInferenceHistory,
  INFERENCE_HISTORY_CHANGED,
  migrateInferenceHistory,
  type InferenceEvent,
  type InferenceRecord,
} from "@/lib/inference/history";

function useInferenceLogStore() {
  const [records, setRecords] = useState<InferenceRecord[]>([]);
  const [events, setEvents] = useState<InferenceEvent[]>([]);
  const [hydrated, setHydrated] = useState(false);
  const reload = useCallback(() => {
    setRecords(getInferenceHistory());
    setEvents(getInferenceEvents());
    setHydrated(true);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const restore = async () => {
      await migrateInferenceHistory();
      if (!cancelled) reload();
    };
    void restore();
    const onStorage = (event: StorageEvent) => {
      if (!event.key || event.key.startsWith("orbiqt:inference-")) reload();
    };
    window.addEventListener(INFERENCE_HISTORY_CHANGED, reload);
    window.addEventListener("storage", onStorage);
    return () => {
      cancelled = true;
      window.removeEventListener(INFERENCE_HISTORY_CHANGED, reload);
      window.removeEventListener("storage", onStorage);
    };
  }, [reload]);

  return { records, events, hydrated };
}

function llmLabel(record: InferenceRecord) {
  if (record.llm_status === "received") return "Narrative received";
  if (record.llm_status === "failed") return "Narrative failed";
  return "Numeric receipt only";
}

function availableWindowCount(record: InferenceRecord) {
  return Object.values(record.payload_windows).filter(isWindowAvailable).length;
}

function featureSource(name: string, record: InferenceRecord) {
  if (!record.provenance) return null;
  if (name === "rain_rate_mmh" || name === "humidity" || name === "cloud_cover") return record.provenance.weather;
  if (name === "f107_flux" || name === "k_index") return record.provenance.space_weather;
  return record.provenance.tle;
}

function HistoryList({ records, selectedId, onSelect }: { records: InferenceRecord[]; selectedId: string | null; onSelect: (id: string) => void }) {
  return (
    <section className="ai-history-panel" aria-labelledby="ai-history-title">
      <div className="ai-panel-heading">
        <div><div className="eyebrow">INFERENCE HISTORY</div><h2 id="ai-history-title">What the model was asked<span className="dot">.</span></h2></div>
        <span>{records.length} run{records.length === 1 ? "" : "s"}</span>
      </div>
      {records.length ? (
        <ol className="ai-history-list">
          {records.map((record) => (
            <li key={record.id}>
              <button type="button" className={`ai-history-entry ${selectedId === record.id ? "is-selected" : ""}`} onClick={() => onSelect(record.id)} aria-pressed={selectedId === record.id}>
                <div className="ai-history-entry-top"><span><Satellite size={13} /> {record.satellite}</span><time dateTime={record.runAt}>{formatLocal(record.runAt)}</time></div>
                <strong>Best minute +{record.best_time_instance.minute_offset}</strong>
                <p>{formatUtc(record.best_time_instance.timestamp)} UTC · rank {formatNumber(record.best_time_instance.rank_score, 3)}</p>
                <div className="ai-history-entry-meta"><span><Clock3 size={12} /> {formatNumber(record.latency_ms, 0)} ms</span><span><Target size={12} /> {availableWindowCount(record)}/3 windows</span><span className={`is-${record.llm_status}`}><Sparkles size={12} /> {llmLabel(record)}</span></div>
              </button>
            </li>
          ))}
        </ol>
      ) : <div className="ai-history-list-empty"><BrainCircuit size={20} /><p>No successful inference matches this satellite filter.</p></div>}
    </section>
  );
}

function DecisionSnapshot({ record }: { record: InferenceRecord }) {
  const receipt = receiptValues(record);
  return (
    <SpotlightCard className="ai-decision-card" spotlightColor="rgba(242, 121, 27, 0.16)">
      <div className="ai-panel-heading"><div><div className="eyebrow">SELECTED DECISION</div><h2>What the model decided<span className="dot">.</span></h2></div><span className={`ai-llm-pill is-${record.llm_status}`}><Sparkles size={13} /> {llmLabel(record)}</span></div>
      <div className="ai-decision-primary"><div><span>BEST MINUTE</span><strong>+{record.best_time_instance.minute_offset}</strong><small>{formatUtc(record.best_time_instance.timestamp)} UTC</small></div><div><span>ORDINAL RANK</span><strong>{formatNumber(record.best_time_instance.rank_score, 4)}</strong><small>Not a probability</small></div><div><span>LATENCY</span><strong>{formatNumber(record.latency_ms, 0)} ms</strong><small>{record.minutes_scored} minutes scored</small></div></div>
      <div className="ai-pass-id"><span>PASS ID</span><code>{record.pass_id}</code></div>
      <div className="ai-window-summary">
        {Object.entries(record.payload_windows).map(([key, window]) => {
          const labels: Record<string, string> = { telemetry_1min: "Telemetry", imagery_3min: "Imagery dump", sar_5min: "Full SAR" };
          return <div key={key} className={!isWindowAvailable(window) ? "is-unavailable" : ""}><span>{labels[key] ?? key}</span>{isWindowAvailable(window) ? <><b>+{window.start_minute_offset} · {window.duration_mins} min</b><small>score {formatNumber(window.window_score, 3)}</small></> : <><b>Unavailable</b><small>{window.error}</small></>}</div>;
        })}
      </div>
      <div className={`ai-receipt-check ${Math.abs(receipt.residual) < 0.02 ? "is-ok" : "is-warning"}`}>{Math.abs(receipt.residual) < 0.02 ? <Check size={15} /> : <Info size={15} />}{Math.abs(receipt.residual) < 0.02 ? "SHAP receipt reconciles within rounding tolerance." : `Rounding residual ${formatNumber(receipt.residual, 4)}.`}</div>
    </SpotlightCard>
  );
}

function ConfigurationDetail({ record }: { record: InferenceRecord }) {
  const fields = [
    ["Satellite", record.config.satellite_name],
    ["Station", `${formatNumber(record.config.lat, 4)}°, ${formatNumber(record.config.lon, 4)}°`],
    ["Elevation", `${formatNumber(record.config.elevation_m, 0)} m`],
    ["Frequency", `${formatNumber(record.config.freq_ghz, 2)} GHz`],
    ["EIRP", `${formatNumber(record.config.eirp_dbw, 1)} dBW`],
    ["G/T", `${formatNumber(record.config.g_t_dbk, 1)} dB/K`],
  ];
  return <div className="ai-config-strip" aria-label="Selected inference configuration">{fields.map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}</div>;
}

function ShapDetail({ record }: { record: InferenceRecord }) {
  if (!record.shap_receipt) {
    return <section className="ai-shap-section" aria-label="SHAP receipt unavailable">{record.provenance && <ProvenanceBadge provenance={record.provenance} />}<SpotlightCard className="ai-narrative-empty" spotlightColor="rgba(242, 121, 27, 0.09)"><Info size={17} /><div><strong>SHAP receipt unavailable</strong><p>The learned ranker was paused while the roster was retrained, so this run has no fabricated explanation.</p></div></SpotlightCard></section>;
  }
  const receiptData = record.shap_receipt;
  const contributions = [...receiptData.additive_contributions].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution));
  const maxAbs = Math.max(...contributions.map((item) => Math.abs(item.contribution)), .0001);
  const receipt = receiptValues(record);
  const explanation = receiptData.llm_explanation;
  const showNarrative = record.llm_status === "received" && explanation;
  return (
    <section className="ai-shap-section" aria-labelledby="ai-shap-title" data-scroll-reveal="up">
      {record.provenance && <ProvenanceBadge provenance={record.provenance} />}
      <div className="ai-section-heading"><div><div className="eyebrow">EXPLAINABILITY RECEIPT</div><h2 id="ai-shap-title">Why this minute won<span className="dot">.</span></h2></div><span><ShieldCheck size={15} /> Full stored SHAP receipt</span></div>
      <div className="ai-shap-grid">
        <SpotlightCard className="ai-shap-card" spotlightColor="rgba(242, 121, 27, 0.11)">
          <div className="ai-card-heading"><div><h3>Signed feature contribution</h3><p>Sorted by absolute influence for this decision.</p></div><span>− lower rank · higher rank +</span></div>
          <div className="ai-shap-bars">
            {contributions.map((item) => {
              const meta = FEATURE_META[item.name] ?? { label: item.name, unit: "" };
              const inputSource = featureSource(item.name, record);
              const width = `${Math.max(3, Math.abs(item.contribution) / maxAbs * 48)}%`;
              return <div className={`ai-shap-row ${item.contribution >= 0 ? "is-positive" : "is-negative"}`} key={item.name}><div><b>{meta.label}</b><small>{formatNumber(item.actual_value, 2)} {meta.unit}{inputSource ? ` · ${provenanceSourceName(inputSource.source)}` : ""}</small></div><div className="ai-shap-axis"><i /><span style={{ width, [item.contribution >= 0 ? "left" : "right"]: "50%" }} /></div><strong>{formatSigned(item.contribution, 4)}</strong></div>;
            })}
          </div>
        </SpotlightCard>
        <div className="ai-receipt-column">
          <SpotlightCard className="ai-equation-card" spotlightColor="rgba(101, 214, 146, 0.08)">
            <div className="ai-card-heading"><div><h3>Additivity check</h3><p>Stored numbers reconcile to the selected rank.</p></div><CheckCircle2 size={18} /></div>
            <div className="ai-equation"><div><span>BASE</span><b>{formatNumber(receiptData.base_value, 4)}</b></div><em>+</em><div><span>EFFECTS</span><b>{formatSigned(receipt.contributionSum, 4)}</b></div><em>=</em><div className="is-final"><span>RANK</span><b>{formatNumber(record.best_time_instance.rank_score, 4)}</b></div></div>
            <p>Ordinal ranking evidence only. It is not confidence, probability, or link availability.</p>
          </SpotlightCard>
          {showNarrative ? <SpotlightCard className="ai-narrative-card" spotlightColor="rgba(242, 121, 27, 0.09)"><div className="ai-card-heading"><div><h3>Stored model narrative</h3><p>Generated from the receipt at run time.</p></div><Sparkles size={18} /></div><div className="ai-markdown"><ReactMarkdown>{explanation}</ReactMarkdown></div></SpotlightCard> : <div className={`ai-narrative-empty is-${record.llm_status}`}><Info size={17} /><div><strong>{record.llm_status === "failed" ? "Narrative generation failed" : "Narrative was skipped"}</strong><p>The complete numeric SHAP receipt remains available and is the authoritative explanation.</p></div></div>}
        </div>
      </div>
    </section>
  );
}

function InfluenceSummary({ records }: { records: InferenceRecord[] }) {
  const features = buildFeatureInfluence(records);
  const maxMean = Math.max(...features.map((feature) => feature.meanAbsoluteContribution), .0001);
  return (
    <section className="ai-influence-section" aria-labelledby="ai-influence-title" data-scroll-reveal="up">
      <div className="ai-section-heading"><div><div className="eyebrow">CROSS-RUN INFLUENCE</div><h2 id="ai-influence-title">What consistently drives decisions<span className="dot">.</span></h2></div><span><BrainCircuit size={15} /> {records.length} filtered run{records.length === 1 ? "" : "s"}</span></div>
      <SpotlightCard className="ai-influence-card" spotlightColor="rgba(242, 121, 27, 0.09)">
        <div className="ai-influence-head"><span>FEATURE</span><span>MEAN |EFFECT|</span><span>DIRECTION</span><span>DOMINANT RUNS</span></div>
        <div className="ai-influence-list">
          {features.map((feature) => <div className="ai-influence-row" key={feature.name}><div><strong>{feature.label}</strong><small>Present in {feature.runs}/{records.length} runs</small></div><div className="ai-influence-meter"><span style={{ width: `${feature.meanAbsoluteContribution / maxMean * 100}%` }} /><b>{formatNumber(feature.meanAbsoluteContribution, 4)}</b></div><div className={feature.meanSignedContribution >= 0 ? "is-positive" : "is-negative"}><strong>{formatSigned(feature.meanSignedContribution, 4)}</strong><small>{feature.positiveRuns}+ / {feature.negativeRuns}−</small></div><div><strong>{feature.dominantRuns}</strong><small>{records.length ? formatNumber(feature.dominantRuns / records.length * 100, 0) : 0}% of runs</small></div></div>)}
        </div>
        <p className="ai-card-footnote">Mean absolute contribution measures influence magnitude. Signed mean shows direction. Neither is a confidence score.</p>
      </SpotlightCard>
    </section>
  );
}

function LatencyTrend({ records }: { records: InferenceRecord[] }) {
  const summary = latencySummary(records);
  const data = [...records].reverse().map((record, index) => ({ index: index + 1, latency: record.latency_ms, at: record.runAt, satellite: record.satellite }));
  return (
    <section className="ai-latency-section" aria-labelledby="ai-latency-title" data-scroll-reveal="up">
      <div className="ai-section-heading"><div><div className="eyebrow">OPERATIONAL HEALTH</div><h2 id="ai-latency-title">Inference latency over time<span className="dot">.</span></h2></div><span><Gauge size={15} /> Client-observed backend latency</span></div>
      <SpotlightCard className="ai-latency-card" spotlightColor="rgba(101, 214, 146, 0.08)">
        <div className="ai-latency-metrics"><div><span>AVERAGE</span><b>{formatNumber(summary.average, 0)} ms</b></div><div><span>P95</span><b>{formatNumber(summary.p95, 0)} ms</b></div><div><span>FASTEST</span><b>{formatNumber(summary.fastest, 0)} ms</b></div><div><span>SLOWEST</span><b>{formatNumber(summary.slowest, 0)} ms</b></div></div>
        <div className="ai-latency-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={data} margin={{ top: 15, right: 10, left: -14, bottom: 0 }}><CartesianGrid stroke="rgba(255,255,255,.07)" strokeDasharray="3 5" vertical={false} /><XAxis dataKey="index" tick={{ fill: "#85827b", fontSize: 10 }} tickLine={false} axisLine={{ stroke: "rgba(255,255,255,.1)" }} /><YAxis tick={{ fill: "#85827b", fontSize: 10 }} tickLine={false} axisLine={false} unit=" ms" width={58} /><Tooltip labelFormatter={(_, payload) => payload?.[0]?.payload ? `${formatLocal(String(payload[0].payload.at))} · ${payload[0].payload.satellite}` : "Inference"} formatter={(value) => [`${formatNumber(Number(value), 0)} ms`, "Latency"]} contentStyle={{ background: "#131412", border: "1px solid rgba(255,255,255,.14)", borderRadius: 10, color: "#f5f3ee", fontSize: 11 }} /><Line type="monotone" dataKey="latency" stroke="#65d692" strokeWidth={2.4} dot={{ r: 3, fill: "#65d692", stroke: "#0a0b0a", strokeWidth: 2 }} activeDot={{ r: 5, fill: "#f2791b" }} /></LineChart></ResponsiveContainer></div>
      </SpotlightCard>
    </section>
  );
}

const EVENT_ICONS = { info: Info, success: CheckCircle2, warning: AlertTriangle, error: XCircle } as const;

function EventStream({ events, onSelectRecord }: { events: InferenceEvent[]; onSelectRecord: (id: string) => void }) {
  return (
    <section className="ai-events-section" aria-labelledby="ai-events-title" data-scroll-reveal="up">
      <div className="ai-section-heading"><div><div className="eyebrow">INFERENCE EVENTS</div><h2 id="ai-events-title">What actually happened<span className="dot">.</span></h2></div><span><Activity size={15} /> Real request transitions only</span></div>
      <div className="ai-event-stream">
        {events.length ? <ol>{events.slice(0, 80).map((item) => { const Icon = EVENT_ICONS[item.severity]; const recordId = item.recordId; return <li className={`ai-event is-${item.severity}`} key={item.id}><span className="ai-event-icon"><Icon size={15} /></span><div><div><strong>{item.title}</strong><time dateTime={item.at}>{new Date(item.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time></div><p>{item.detail}</p></div>{recordId && <button type="button" onClick={() => onSelectRecord(recordId)}>Inspect</button>}</li>; })}</ol> : <div className="ai-events-empty"><Radio size={18} /><span>Real request events will appear after the next pass-analysis request.</span></div>}
      </div>
    </section>
  );
}

export default function InferenceLogsPageClient() {
  const { records, events, hydrated } = useInferenceLogStore();
  const [satelliteFilter, setSatelliteFilter] = useState("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const satellites = useMemo(() => [...new Set(records.map((record) => record.satellite))].sort(), [records]);
  const filtered = useMemo(() => satelliteFilter === "all" ? records : records.filter((record) => record.satellite === satelliteFilter), [records, satelliteFilter]);
  const selected = filtered.find((record) => record.id === selectedId) ?? filtered[0] ?? null;

  useEffect(() => {
    if (!filtered.length && selectedId) {
      const timer = window.setTimeout(() => setSelectedId(null), 0);
      return () => window.clearTimeout(timer);
    }
    if (filtered.length && !filtered.some((record) => record.id === selectedId)) {
      const timer = window.setTimeout(() => setSelectedId(filtered[0].id), 0);
      return () => window.clearTimeout(timer);
    }
    return undefined;
  }, [filtered, selectedId]);

  const selectRecord = (id: string) => {
    const target = records.find((record) => record.id === id);
    if (target && satelliteFilter !== "all" && target.satellite !== satelliteFilter) setSatelliteFilter("all");
    setSelectedId(id);
    window.setTimeout(() => document.getElementById("ai-selected-decision")?.scrollIntoView({ behavior: "smooth", block: "start" }), 0);
  };

  return (
    <div className="orbiqt-page ai-logs-page">
      <main id="ai-logs" className="ai-logs-main">
        <MissionContextBar />
        <section className="ai-logs-heading site-shell" data-scroll-reveal="up" aria-labelledby="ai-logs-page-title">
          <div><div className="eyebrow">INFERENCE &amp; EXPLAINABILITY HISTORY</div><h1 id="ai-logs-page-title" className="display">Audit every model decision<span className="dot">.</span></h1><p>Review what the pass model was asked, inspect its stored SHAP receipt, and track influence and latency across real runs.</p></div>
          <div className="ai-logs-heading-status"><span className={records.length ? "is-ready" : "is-idle"}><i /> {records.length ? `${records.length} stored inference${records.length === 1 ? "" : "s"}` : hydrated ? "Waiting for the first inference" : "Restoring server history"}</span><small>Server-backed history · browser cache read-through · newest first</small></div>
        </section>

        <div className="site-shell ai-logs-content">
          <section className="ai-log-controls" aria-label="Inference history filters">
            <div><Filter size={15} /><label htmlFor="ai-satellite-filter">Satellite</label><select id="ai-satellite-filter" value={satelliteFilter} onChange={(event) => setSatelliteFilter(event.target.value)}><option value="all">All satellites ({records.length})</option>{satellites.map((satellite) => <option value={satellite} key={satellite}>{satellite} ({records.filter((record) => record.satellite === satellite).length})</option>)}</select></div>
            <p><Info size={14} /> The server is authoritative. The browser cache only keeps the audit view responsive; real `/simulate-pass` requests create the records.</p>
          </section>

          {!hydrated ? <section className="ai-logs-empty"><TimerReset className="spin" size={22} /><div><h2>Restoring inference history</h2><p>Reading the browser-local decision store.</p></div></section> : !records.length ? <section className="ai-logs-empty"><BrainCircuit size={24} /><div><h2>No inference history yet</h2><p>Run Pass Analytics, Simulator, or Payload Scheduling once. The successful response and its factual event trail will appear here automatically.</p><div><Link href="/analytics">Run Pass Analytics</Link><Link href="/simulator">Open Simulator</Link><Link href="/payloads">Open Payloads</Link></div></div></section> : (
            <>
              <div className="ai-overview-grid" id="ai-selected-decision" data-scroll-reveal="up"><HistoryList records={filtered} selectedId={selected?.id ?? null} onSelect={setSelectedId} />{selected ? <DecisionSnapshot record={selected} /> : <div className="ai-filter-empty"><Satellite size={22} /><h2>No runs for this satellite</h2><p>Choose another satellite filter to inspect stored decisions.</p></div>}</div>
              {selected && <><ConfigurationDetail record={selected} /><ShapDetail record={selected} /></>}
              {filtered.length > 0 && <div className="ai-analysis-grid"><InfluenceSummary records={filtered} /><LatencyTrend records={filtered} /></div>}
            </>
          )}
          <EventStream events={events} onSelectRecord={selectRecord} />
        </div>
        <footer className="analytics-footer ai-logs-footer site-shell"><span className="analytics-footer-logo">ORBIQT</span><span>Trace the decision. Trust the evidence.</span><Link href="/analytics">Run Analytics <span aria-hidden="true">→</span></Link></footer>
      </main>
    </div>
  );
}
