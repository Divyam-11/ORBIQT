"use client";

import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CalendarClock,
  Check,
  CheckCircle2,
  Clipboard,
  Download,
  ExternalLink,
  Gauge,
  Info,
  Layers3,
  Play,
  RefreshCw,
  Satellite,
  Target,
  Timer,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import MissionContextBar from "@/components/mission/MissionContextBar";
import AsyncState from "@/components/shared/AsyncState";
import SpecularButton from "@/components/SpecularButton";
import SpotlightCard from "@/components/SpotlightCard";
import { usePassAnalysis } from "@/hooks/usePassAnalysis";
import { ApiError, isWindowAvailable, type LinkBudgetConfig, type PassMinute, type SimulatePassResponse } from "@/lib/api/types";
import {
  buildScheduleExport,
  parseResponseSatellite,
  type PayloadKey,
} from "@/lib/analytics/derivations";
import { formatDuration, formatLocal, formatNumber, formatUtc } from "@/lib/analytics/formatters";
import { missionConfigKey } from "@/lib/mission/config";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";
import {
  buildConflicts,
  conflictFor,
  conflictWith,
  normalizePayloadRows,
  payloadLabel,
  payloadRow,
  timelineBounds,
  timelineGeometry,
  type PayloadConflict,
  type PayloadScheduleRow,
} from "@/lib/payloads/derivations";

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.message === "Could not find an upcoming pass.") return "No pass above 10° was found in the next two days. Try another satellite or ground station.";
    if (error.message === "Model not loaded. Train the AI model first.") return "The ranking model is not available on this backend yet.";
    return error.message;
  }
  return "The payload scheduler could not read a valid pass result. Please try again.";
}

function payloadIcon(key: PayloadKey) {
  if (key === "telemetry_1min") return <Activity size={18} aria-hidden="true" />;
  if (key === "imagery_3min") return <Layers3 size={18} aria-hidden="true" />;
  return <BarChart3 size={18} aria-hidden="true" />;
}

function PassIdentity({ result, config, mounted, updatedAt }: { result: SimulatePassResponse; config: LinkBudgetConfig; mounted: boolean; updatedAt: number }) {
  const first = result.pass_data[0]?.timestamp;
  const last = result.pass_data[result.pass_data.length - 1]?.timestamp;
  return (
    <div className="payloads-identity" aria-label="Payload schedule metadata">
      <div><span>Satellite</span><strong>{parseResponseSatellite(result.pass_id, config.satellite_name)}</strong><small>{result.pass_id}</small></div>
      <div><span>Pass span</span><strong>{formatDuration(result.pass_data.length)}</strong><small>{formatUtc(first ?? "")} → {formatUtc(last ?? "")} UTC</small></div>
      <div><span>Best minute</span><strong>Offset +{result.best_time_instance.minute_offset}</strong><small>{formatUtc(result.best_time_instance.timestamp)} UTC · {formatNumber(result.best_time_instance.rank_score, 3)} ordinal</small></div>
      <div><span>Result</span><strong>{updatedAt ? formatLocal(new Date(updatedAt), mounted) : "Cached"}</strong><small>{formatNumber(result.latency_ms, 0)} ms engine latency</small></div>
    </div>
  );
}

function PayloadCatalogue({ rows, selected, preferred, conflicts, onSelect, onPrefer }: { rows: PayloadScheduleRow[]; selected: PayloadKey | null; preferred: PayloadKey | null; conflicts: PayloadConflict[]; onSelect: (key: PayloadKey) => void; onPrefer: (key: PayloadKey) => void }) {
  return (
    <section className="payloads-catalogue" aria-labelledby="payload-catalogue-title" data-scroll-reveal="up">
      <div className="payloads-section-heading">
        <div><div className="eyebrow">PAYLOAD CATALOGUE</div><h2 id="payload-catalogue-title">Three payloads. One pass<span className="dot">.</span></h2></div>
        <span className="payloads-section-aside"><Info size={14} /> Durations are fixed by the backend</span>
      </div>
      <div className="payloads-catalogue-grid">
        {rows.map((row) => {
          const preferredState = preferred === row.key;
          const rowConflicts = conflictFor(conflicts, row.key).filter((conflict) => conflict.hasConflict);
          return (
            <article className={`payloads-catalogue-card ${selected === row.key ? "is-selected" : ""} ${preferredState ? "is-preferred" : ""} ${!row.available ? "is-unavailable" : ""}`} key={row.key}>
              <button type="button" className="payloads-card-select" onClick={() => onSelect(row.key)} disabled={!row.available} aria-pressed={selected === row.key}>
                <div className="payloads-card-top"><span className="payloads-card-icon">{payloadIcon(row.key)}</span><span className="payloads-card-code">{row.shortLabel}</span><span className="payloads-card-duration"><Timer size={13} /> {row.requiredDuration} min</span></div>
                <h3>{row.label}</h3>
                <p>{row.description}</p>
                {row.available ? (
                  <div className="payloads-card-metrics"><span><small>START</small><b>+{row.startOffset} min</b></span><span><small>MEAN RANK / MIN</small><b>{formatNumber(row.meanRank, 3)}</b></span><span><small>CONFLICTS</small><b>{rowConflicts.length ? `${rowConflicts.length} pair${rowConflicts.length === 1 ? "" : "s"}` : "None"}</b></span></div>
                ) : (
                  <div className="payloads-card-unavailable"><AlertTriangle size={15} /><span>{row.unavailableReason}</span></div>
                )}
              </button>
              {row.available && <button type="button" className={`payloads-prefer-button ${preferredState ? "is-active" : ""}`} onClick={() => onPrefer(row.key)}>{preferredState ? <><Check size={14} /> Preferred</> : "Set as preferred"}</button>}
            </article>
          );
        })}
      </div>
    </section>
  );
}

function ConflictTimeline({ rows, conflicts, selected, preferred, passData, bestMinute, onSelect }: { rows: PayloadScheduleRow[]; conflicts: PayloadConflict[]; selected: PayloadKey | null; preferred: PayloadKey | null; passData: PassMinute[]; bestMinute: number; onSelect: (key: PayloadKey) => void }) {
  const bounds = timelineBounds(passData);
  const tickMinutes = passData.filter((minute) => minute.minute_offset === bounds.start || minute.minute_offset === bounds.end || minute.minute_offset % (passData.length > 18 ? 5 : 2) === 0);
  return (
    <section className="payloads-timeline-section" aria-labelledby="payload-timeline-title" data-scroll-reveal="up">
      <div className="payloads-section-heading"><div><div className="eyebrow">CONFLICT TIMELINE</div><h2 id="payload-timeline-title">See where the optima collide<span className="dot">.</span></h2></div><span className="payloads-section-aside">One shared downlink at a time</span></div>
      <SpotlightCard className="payloads-timeline-card" spotlightColor="rgba(242, 121, 27, 0.12)">
        <div className="payloads-timeline-note"><span><i className="payloads-legend-swatch is-preferred" /> Preferred / selected</span><span><i className="payloads-legend-swatch is-conflict" /> Shared minutes</span><span><i className="payloads-legend-swatch is-clear" /> Clear relative to preference</span><span><Target size={14} /> Best minute</span></div>
        <div className="payloads-timeline-scroll">
          <div className="payloads-timeline-axis" style={{ marginLeft: "148px" }}>
            {tickMinutes.map((minute) => <span key={minute.minute_offset} style={{ left: `${((minute.minute_offset - bounds.start) / bounds.span) * 100}%` }}>+{minute.minute_offset}</span>)}
          </div>
          <div className="payloads-lanes" role="list" aria-label="Payload window timeline">
            {rows.map((row) => {
              const geometry = timelineGeometry(row, bounds);
              const rowConflicts = conflictFor(conflicts, row.key);
              const hasConflict = rowConflicts.some((conflict) => conflict.hasConflict && (!preferred || row.key === preferred || conflictWith(conflict, preferred) === row.key));
              const isPreferred = preferred === row.key;
              const isSelected = selected === row.key;
              return (
                <div className={`payloads-lane ${isSelected ? "is-selected" : ""}`} role="listitem" key={row.key}>
                  <div className="payloads-lane-label"><span className="payloads-lane-code">{row.shortLabel}</span><div><b>{row.label}</b><small>{row.requiredDuration} minute{row.requiredDuration === 1 ? "" : "s"}</small></div></div>
                  <div className="payloads-lane-track">
                    <span className="payloads-lane-grid" aria-hidden="true" />
                    <span className="payloads-best-marker" style={{ left: `${((bestMinute - bounds.start) / bounds.span) * 100}%` }} aria-hidden="true" />
                    {geometry ? <button type="button" className={`payloads-window-bar ${isPreferred ? "is-preferred" : isSelected ? "is-selected" : ""} ${hasConflict ? "is-conflict" : "is-clear"}`} style={{ left: `${geometry.left}%`, width: `${Math.max(geometry.width, 3.2)}%` }} onClick={() => onSelect(row.key)} aria-label={`${row.label}, offset ${row.startOffset} to ${row.endOffset}, ${row.duration} minutes, ${hasConflict ? "conflicts with preferred window" : "clear relative to preferred window"}`}><span>{row.shortLabel}</span><small>+{row.startOffset}–{row.endOffset}</small></button> : <span className="payloads-unavailable-lane"><AlertTriangle size={14} /> {row.unavailableReason}</span>}
                  </div>
                </div>
              );
            })}
          </div>
          <div className="payloads-axis-footer"><span>{formatUtc(passData[0]?.timestamp ?? "")} UTC</span><span>{formatUtc(passData[passData.length - 1]?.timestamp ?? "")} UTC</span></div>
        </div>
        <p className="payloads-timeline-footnote">These are independent best windows. Selecting one does not automatically move the others.</p>
      </SpotlightCard>
    </section>
  );
}

function ConflictSummary({ rows, conflicts, preferred, selected, onPrefer }: { rows: PayloadScheduleRow[]; conflicts: PayloadConflict[]; preferred: PayloadKey | null; selected: PayloadKey | null; onPrefer: (key: PayloadKey) => void }) {
  const selectedRow = payloadRow(rows, selected);
  const preferredRow = payloadRow(rows, preferred);
  const preferredConflicts = preferred ? conflictFor(conflicts, preferred).filter((conflict) => conflict.hasConflict) : [];
  const clearCount = preferred ? conflictFor(conflicts, preferred).filter((conflict) => !conflict.hasConflict).length : 0;
  return (
    <SpotlightCard className="payloads-decision-card" spotlightColor="rgba(242, 121, 27, 0.18)">
      <div className="payloads-decision-heading"><div><div className="eyebrow">SCHEDULING CHOICE</div><h2>{preferredRow ? "Your pass priority" : "Choose the pass priority"}<span className="dot">.</span></h2></div><CalendarClock size={20} aria-hidden="true" /></div>
      {!preferredRow ? (
        <>
          <p className="payloads-decision-copy">Inspect an available optimum, then explicitly mark the transmission you want to carry forward. Nothing is reserved on the backend.</p>
          {selectedRow?.available ? <button type="button" className="payloads-primary-button" onClick={() => onPrefer(selectedRow.key)}><Target size={16} /> Set {selectedRow.label} as preferred</button> : <span className="payloads-decision-empty"><Info size={15} /> Select an available window above.</span>}
        </>
      ) : (
        <>
          <div className="payloads-preferred-name"><span className="payloads-card-icon">{payloadIcon(preferredRow.key)}</span><div><span>Preferred for this pass</span><strong>{preferredRow.label}</strong><small>{preferredRow.duration} minute window · offset +{preferredRow.startOffset} to +{preferredRow.endOffset}</small></div></div>
          <div className="payloads-decision-metrics"><div><span>Mean rank / min</span><b>{formatNumber(preferredRow.meanRank, 3)}</b></div><div><span>Within-duration score</span><b>{formatNumber(preferredRow.rawWindowScore, 3)}</b></div></div>
          <p className="payloads-score-note"><Info size={14} /> Raw score is a sum; mean rank is the fairer cross-duration comparison.</p>
          <div className={`payloads-decision-status ${preferredConflicts.length ? "is-conflict" : "is-clear"}`}>{preferredConflicts.length ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />} {preferredConflicts.length ? `Conflicts with ${preferredConflicts.map((conflict) => payloadLabel(conflictWith(conflict, preferredRow.key))).join(" and ")}.` : `Clear against ${clearCount} other returned optimum${clearCount === 1 ? "" : "a"}.`}</div>
          <button type="button" className="payloads-change-button" onClick={() => onPrefer(preferredRow.key)}><X size={14} /> Clear preference</button>
        </>
      )}
    </SpotlightCard>
  );
}

function ConflictList({ rows, conflicts, preferred }: { rows: PayloadScheduleRow[]; conflicts: PayloadConflict[]; preferred: PayloadKey | null }) {
  return (
    <section className="payloads-conflict-list" aria-labelledby="payload-conflict-list-title">
      <div className="payloads-section-heading"><div><div className="eyebrow">PAIRWISE READOUT</div><h2 id="payload-conflict-list-title">What competes for the same minutes<span className="dot">?</span></h2></div><span className="payloads-section-aside"><AlertTriangle size={14} /> Text alternative to the timeline</span></div>
      <div className="payloads-conflict-items">
        {rows.filter((row) => !row.available).map((row) => <div className="payloads-conflict-item is-unavailable" key={row.key}><AlertTriangle size={17} /><div><strong>{row.label}</strong><p>{row.unavailableReason}</p></div><span>Not evaluated</span></div>)}
        {conflicts.map((conflict) => {
          const first = payloadLabel(conflict.first);
          const second = payloadLabel(conflict.second);
          const preferredConflict = preferred && conflict.hasConflict && (conflict.first === preferred || conflict.second === preferred);
          return <div className={`payloads-conflict-item ${conflict.hasConflict ? "is-conflict" : "is-clear"} ${preferredConflict ? "is-preferred-conflict" : ""}`} key={`${conflict.first}-${conflict.second}`}>{conflict.hasConflict ? <AlertTriangle size={17} /> : <CheckCircle2 size={17} />}<div><strong>{first} <span>↔</span> {second}</strong><p>{conflict.hasConflict ? `Both request minute +${conflict.overlapStart} to +${conflict.overlapEnd}; they share ${conflict.overlapMinutes} scored minute${conflict.overlapMinutes === 1 ? "" : "s"}.` : `No overlap${conflict.gapMinutes ? ` · ${conflict.gapMinutes} clear scored minute${conflict.gapMinutes === 1 ? "" : "s"} between windows` : ""}.`}</p></div><span>{preferredConflict ? "Preferred conflict" : conflict.hasConflict ? "Overlap" : "Clear"}</span></div>;
        })}
        {!conflicts.length && !rows.some((row) => !row.available) && <div className="payloads-conflict-empty"><CheckCircle2 size={18} /> Only one payload window is available for this pass, so there is no pairwise conflict.</div>}
      </div>
    </section>
  );
}

function ComparisonTable({ rows, conflicts, preferred, onSelect }: { rows: PayloadScheduleRow[]; conflicts: PayloadConflict[]; preferred: PayloadKey | null; onSelect: (key: PayloadKey) => void }) {
  return (
    <section className="payloads-comparison" aria-labelledby="payload-comparison-title">
      <div className="payloads-section-heading"><div><div className="eyebrow">WINDOW COMPARISON</div><h2 id="payload-comparison-title">Compare the returned windows<span className="dot">.</span></h2></div><span className="payloads-section-aside">Fixed payload order · mean rank first</span></div>
      <SpotlightCard className="payloads-table-card" spotlightColor="rgba(101, 214, 146, 0.08)">
        <div className="payloads-table-wrap"><table><caption className="sr-only">Payload window comparison</caption><thead><tr><th scope="col">Payload</th><th scope="col">Availability</th><th scope="col">Start UTC</th><th scope="col">Offset</th><th scope="col">Duration</th><th scope="col">Mean rank / min</th><th scope="col">Window score</th><th scope="col">Conflicts</th></tr></thead><tbody>{rows.map((row) => { const rowConflicts = conflictFor(conflicts, row.key).filter((conflict) => conflict.hasConflict); return <tr key={row.key} className={preferred === row.key ? "is-preferred" : ""}><td><button type="button" onClick={() => row.available && onSelect(row.key)} disabled={!row.available}><span className="payloads-table-code">{row.shortLabel}</span><strong>{row.label}</strong></button></td><td><span className={`payloads-table-status ${row.available ? "is-available" : "is-unavailable"}`}>{row.available ? <><CheckCircle2 size={13} /> Available</> : <><AlertTriangle size={13} /> Unavailable</>}</span>{!row.available && <small>{row.unavailableReason}</small>}</td><td>{row.available ? formatUtc(row.startTimestamp ?? "") : "—"}</td><td>{row.available ? `+${row.startOffset}–+${row.endOffset}` : "—"}</td><td>{row.available ? formatDuration(row.duration ?? row.requiredDuration) : `${row.requiredDuration} min required`}</td><td className="payloads-table-primary">{formatNumber(row.meanRank, 3)}</td><td>{formatNumber(row.rawWindowScore, 3)}</td><td>{row.available ? rowConflicts.length || "None" : "—"}</td></tr>; })}</tbody></table></div>
        <p className="payloads-table-note"><Info size={14} /> Window score is a summed rank output and is only meaningful within one duration. Mean rank per minute is the cross-payload comparison.</p>
      </SpotlightCard>
    </section>
  );
}

function WindowEvidence({ row, bestMinute }: { row: PayloadScheduleRow | undefined; bestMinute: number }) {
  if (!row || !row.available) return null;
  const chartData = row.minutes.map((minute) => ({ ...minute, minute_offset: Number(minute.minute_offset) }));
  const isSingleMinute = row.minutes.length === 1;
  return (
    <section className="payloads-evidence" aria-labelledby="payload-evidence-title" data-scroll-reveal="up">
      <div className="payloads-section-heading"><div><div className="eyebrow">SELECTED WINDOW EVIDENCE</div><h2 id="payload-evidence-title">Inspect every minute it carries<span className="dot">.</span></h2></div><span className="payloads-section-aside"><Target size={14} /> {row.label} · +{row.startOffset} to +{row.endOffset}</span></div>
      <div className="payloads-evidence-grid">
        <SpotlightCard className="payloads-evidence-chart" spotlightColor="rgba(242, 121, 27, 0.1)">
          <div className="payloads-evidence-chart-heading"><div><h3>Rank and signal through the window</h3><p>Only constituent pass minutes are shown.</p></div><Activity size={18} color="#f2791b" /></div>
          {isSingleMinute ? <div className="payloads-single-minute"><span>ONE SCORED MINUTE</span><strong>+{row.minutes[0].minute_offset}</strong><small>{formatUtc(row.minutes[0].timestamp)} UTC · rank {formatNumber(row.minutes[0].rank_score, 3)} · SNR {formatNumber(row.minutes[0].snr_db, 2)} dB</small></div> : <div className="payloads-evidence-chart-wrap"><ResponsiveContainer width="100%" height="100%"><LineChart data={chartData} margin={{ top: 12, right: 8, left: -18, bottom: 0 }}><CartesianGrid stroke="rgba(255,255,255,0.08)" strokeDasharray="3 5" vertical={false} /><XAxis dataKey="minute_offset" tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={{ stroke: "rgba(255,255,255,0.12)" }} /><YAxis yAxisId="snr" tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={false} width={38} /><YAxis yAxisId="rank" orientation="right" tick={{ fill: "#9b9a93", fontSize: 10 }} tickLine={false} axisLine={false} width={42} /><Tooltip labelFormatter={(label) => `Offset +${label}`} formatter={(value, name) => [formatNumber(Number(value), 2), name]} contentStyle={{ background: "#131412", border: "1px solid rgba(255,255,255,0.14)", borderRadius: 10, color: "#f5f3ee", fontSize: 11 }} /><ReferenceLine x={bestMinute} stroke="#ffbd65" strokeDasharray="4 4" /><Line yAxisId="snr" dataKey="snr_db" name="SNR (dB)" stroke="#65d692" strokeWidth={2.4} dot={{ r: 3, fill: "#65d692" }} /><Line yAxisId="rank" dataKey="rank_score" name="Rank score" stroke="#f2791b" strokeWidth={2.2} dot={{ r: 3, fill: "#f2791b" }} /></LineChart></ResponsiveContainer></div>}
        </SpotlightCard>
        <SpotlightCard className="payloads-quality-card" spotlightColor="rgba(101, 214, 146, 0.09)">
          <div className="payloads-evidence-chart-heading"><div><h3>Window quality</h3><p>Factual model and link evidence.</p></div><Gauge size={18} color="#65d692" /></div>
          <div className="payloads-quality-grid"><div><span>Mean rank</span><b>{formatNumber(row.meanRank, 3)}</b></div><div><span>Rank spread</span><b>{formatNumber(row.rankSpread, 3)}</b></div><div><span>Mean SNR</span><b>{formatNumber(row.meanSnr, 2)} dB</b></div><div><span>Min elevation</span><b>{formatNumber(row.minimumElevation, 1)}°</b></div><div><span>Peak rain</span><b>{formatNumber(row.peakRain, 2)} mm/h</b></div><div><span>Minutes</span><b>{row.minutes.length} / {row.requiredDuration}</b></div></div>
          <p className="payloads-quality-note">Rank spread shows how evenly the model score is carried across this window. It is not a confidence percentage.</p>
        </SpotlightCard>
      </div>
      <SpotlightCard className="payloads-minute-table-card" spotlightColor="rgba(255, 255, 255, 0.06)">
        <div className="payloads-evidence-chart-heading"><div><h3>Constituent minutes</h3><p>UTC is primary for scheduling.</p></div><span className="payloads-evidence-count">{row.minutes.length} minute{row.minutes.length === 1 ? "" : "s"}</span></div>
        <div className="payloads-minute-table-wrap"><table><caption className="sr-only">Constituent minute details for selected payload window</caption><thead><tr><th scope="col">Position</th><th scope="col">UTC</th><th scope="col">Offset</th><th scope="col">Rank</th><th scope="col">SNR</th><th scope="col">Elevation</th><th scope="col">Range</th><th scope="col">Rain</th></tr></thead><tbody>{row.minutes.map((minute, index) => <tr className={minute.minute_offset === bestMinute ? "is-best" : ""} key={`${row.key}-${minute.minute_offset}`}><td>{index + 1} of {row.minutes.length}{minute.minute_offset === bestMinute && <span className="payloads-best-tag">BEST</span>}</td><td>{formatUtc(minute.timestamp)}</td><td>+{minute.minute_offset}</td><td>{formatNumber(minute.rank_score, 3)}</td><td>{formatNumber(minute.snr_db, 2)} dB</td><td>{formatNumber(minute.elevation_deg, 1)}°</td><td>{formatNumber(minute.slant_range_km, 0)} km</td><td>{formatNumber(minute.rain_rate_mmh, 2)} mm/h</td></tr>)}</tbody></table></div>
      </SpotlightCard>
    </section>
  );
}

function HandoffActions({ result, config, preferred, selected }: { result: SimulatePassResponse; config: LinkBudgetConfig; preferred: PayloadKey | null; selected: PayloadKey | null }) {
  const [copied, setCopied] = useState(false);
  const schedule = preferred ? buildScheduleExport(result, config, preferred) : null;
  const payloadQuery = selected ? `?payload=${encodeURIComponent(selected)}` : "";
  if (!schedule) return <section className="payloads-handoff payloads-handoff-empty" aria-label="Operator handoff"><div><div className="eyebrow">OPERATOR HANDOFF</div><h2>Choose a preferred window first<span className="dot">.</span></h2><p>Once a window is explicitly preferred, you can carry its UTC schedule into Analytics or the Simulator.</p></div></section>;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(schedule, null, 2));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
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
  return <section className="payloads-handoff" aria-label="Operator handoff"><div><div className="eyebrow">OPERATOR HANDOFF</div><h2>Carry the preferred window forward<span className="dot">.</span></h2><p>Exported schedules are a local handoff. The backend has not reserved a transmission.</p></div><div className="payloads-handoff-actions"><button type="button" className="secondary-action" onClick={copy}>{copied ? <Check size={16} /> : <Clipboard size={16} />}{copied ? "Copied" : "Copy schedule JSON"}</button><button type="button" className="secondary-action" onClick={download}><Download size={16} /> Download JSON</button><Link className="secondary-action" href={`/analytics${payloadQuery}`}><ExternalLink size={16} /> Explain in Analytics</Link><Link className="secondary-action" href={`/simulator${payloadQuery}`}><Play size={16} /> Replay in Simulator</Link></div></section>;
}

function RunPanel({ config, hydrated, running, stale, onRun }: { config: LinkBudgetConfig; hydrated: boolean; running: boolean; stale: boolean; onRun: () => void }) {
  return <SpotlightCard className="payloads-run-panel" spotlightColor="rgba(242, 121, 27, 0.16)"><div className="payloads-run-top"><div><span className="payloads-run-kicker"><Satellite size={15} /> SCHEDULE INPUT</span><h2>Calculate the windows for this pass.</h2></div><span className={`payloads-run-status ${stale ? "is-stale" : ""}`}><i /> {stale ? "Configuration changed" : "Ready to calculate"}</span></div><div className="payloads-run-grid"><div><span>Satellite</span><strong>{config.satellite_name}</strong></div><div><span>Ground station</span><strong>{formatNumber(config.lat, 3)}°, {formatNumber(config.lon, 3)}°</strong></div><div><span>Link</span><strong>{formatNumber(config.freq_ghz, 2)} GHz</strong></div></div><div className="payloads-run-bottom"><p>Uses the shared next-pass solver and returns one independently optimal window for each fixed payload duration.</p><SpecularButton type="button" size="sm" className="payloads-run-button" disabled={!hydrated || running} onClick={onRun}>{running ? <><RefreshCw className="spin" size={15} /> Calculating</> : <><Play size={15} fill="currentColor" /> Calculate windows</>}</SpecularButton></div></SpotlightCard>;
}

export default function PayloadsPageClient() {
  const { config, hydrated } = useMissionConfig();
  const currentConfigKey = missionConfigKey(config);
  const pass = usePassAnalysis(config);
  const [lastResult, setLastResult] = useState<SimulatePassResponse | null>(null);
  const [lastResultKey, setLastResultKey] = useState<string | null>(null);
  const [runError, setRunError] = useState("");
  const [mounted, setMounted] = useState(false);
  const [requestedPayload, setRequestedPayload] = useState<PayloadKey | null>(null);
  const [selectedPayload, setSelectedPayload] = useState<PayloadKey | null>(null);
  const [preferredPayload, setPreferredPayload] = useState<PayloadKey | null>(null);
  const isStale = Boolean(lastResult && lastResultKey && lastResultKey !== currentConfigKey);
  const result = !isStale ? pass.data ?? lastResult : null;
  const rows = useMemo(() => result ? normalizePayloadRows(result) : [], [result]);
  const conflicts = useMemo(() => buildConflicts(rows), [rows]);
  const selectedRow = payloadRow(rows, selectedPayload);

  useEffect(() => {
    const timer = window.setTimeout(() => setMounted(true), 0);
    const queryPayload = new URLSearchParams(window.location.search).get("payload");
    if (queryPayload === "telemetry_1min" || queryPayload === "imagery_3min" || queryPayload === "sar_5min") {
      window.setTimeout(() => setRequestedPayload(queryPayload), 0);
    }
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!pass.data) return;
    const timer = window.setTimeout(() => {
      setLastResult(pass.data!);
      setLastResultKey(currentConfigKey);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [currentConfigKey, pass.data]);

  useEffect(() => {
    if (!result) {
      const timer = window.setTimeout(() => {
        setSelectedPayload(null);
        setPreferredPayload(null);
      }, 0);
      return () => window.clearTimeout(timer);
    }
    const requested = requestedPayload && isWindowAvailable(result.payload_windows[requestedPayload]) ? requestedPayload : null;
    const firstAvailable = rows.find((row) => row.available)?.key ?? null;
    const selectionIsValid = selectedPayload && rows.some((row) => row.key === selectedPayload && row.available);
    const preferenceIsValid = preferredPayload && rows.some((row) => row.key === preferredPayload && row.available);
    const timers: number[] = [];
    if (!selectionIsValid || (requested && selectedPayload !== requested)) {
      timers.push(window.setTimeout(() => {
        setSelectedPayload(requested ?? firstAvailable);
        if (requested) setRequestedPayload(null);
      }, 0));
    }
    if (!preferenceIsValid) timers.push(window.setTimeout(() => setPreferredPayload(null), 0));
    return () => timers.forEach((timer) => window.clearTimeout(timer));
  }, [preferredPayload, requestedPayload, result, rows, selectedPayload]);

  const runPayloads = useCallback(async () => {
    setRunError("");
    try {
      const nextResult = await pass.run();
      setLastResult(nextResult);
      setLastResultKey(currentConfigKey);
      setPreferredPayload(null);
      setSelectedPayload((current) => current && isWindowAvailable(nextResult.payload_windows[current]) ? current : null);
    } catch (error) {
      setRunError(errorMessage(error));
    }
  }, [currentConfigKey, pass]);

  const isRunning = pass.isFetching;
  return <div className="orbiqt-page payloads-page"><main id="payloads" className="payloads-main"><MissionContextBar /><section className="payloads-heading site-shell" data-scroll-reveal="up" aria-labelledby="payloads-page-title"><div><div className="eyebrow">PAYLOAD SCHEDULING</div><h1 id="payloads-page-title" className="display">Resolve the pass conflict<span className="dot">.</span></h1><p>Compare each independently optimal downlink window, inspect overlap, and choose the transmission this pass should carry.</p></div><div className="payloads-heading-status"><span className={`payloads-heading-pill ${result ? "is-ready" : isRunning ? "is-loading" : isStale ? "is-stale" : "is-idle"}`}><i /> {result ? "Pass windows ready" : isRunning ? "Calculating pass" : isStale ? "Configuration changed" : "Ready to calculate"}</span><small>{result ? `Result age · ${pass.dataUpdatedAt ? formatLocal(new Date(pass.dataUpdatedAt), mounted) : "cached"}` : "No schedule calculated for this configuration."}</small></div></section><div className="site-shell payloads-content"><RunPanel config={config} hydrated={hydrated} running={isRunning} stale={isStale} onRun={() => void runPayloads()} />{runError && <div className="payloads-inline-error" role="alert"><Info size={17} /><span>{runError}</span><button type="button" onClick={() => void runPayloads()}><RefreshCw size={15} /> Retry</button></div>}{isRunning && <AsyncState tone="loading" icon={<RefreshCw className="spin" size={20} />} title="Calculating payload windows" body="Finding the next pass, scoring each minute, and returning one independent optimum per payload duration." />}{!isRunning && !result && !runError && !isStale && <AsyncState icon={<Timer size={21} />} title="No schedule loaded yet" body="Run the shared pass analysis to compare telemetry, imagery, and SAR windows." action={<button className="secondary-action" type="button" onClick={() => void runPayloads()}><Play size={15} /> Calculate the first schedule</button>} />}{!isRunning && !result && runError && <AsyncState tone="error" icon={<Info size={21} />} title="Scheduling unavailable" body={runError} action={<button className="secondary-action" type="button" onClick={() => void runPayloads()}><RefreshCw size={15} /> Try again</button>} />}{!isRunning && isStale && <AsyncState tone="neutral" icon={<AlertTriangle size={21} />} title="Configuration changed" body="The visible windows belong to an earlier mission configuration. Calculate the current values before choosing or exporting a payload." action={<button className="secondary-action" type="button" onClick={() => void runPayloads()}><Play size={15} /> Calculate current configuration</button>} />}{!isRunning && result && <div className="payloads-results" key={`${result.pass_id}-${lastResultKey}`}><PassIdentity result={result} config={config} mounted={mounted} updatedAt={pass.dataUpdatedAt} /><PayloadCatalogue rows={rows} selected={selectedPayload} preferred={preferredPayload} conflicts={conflicts} onSelect={setSelectedPayload} onPrefer={(key) => setPreferredPayload((current) => current === key ? null : key)} /><ConflictTimeline rows={rows} conflicts={conflicts} selected={selectedPayload} preferred={preferredPayload} passData={result.pass_data} bestMinute={result.best_time_instance.minute_offset} onSelect={setSelectedPayload} /><div className="payloads-workspace-grid"><ConflictSummary rows={rows} conflicts={conflicts} preferred={preferredPayload} selected={selectedPayload} onPrefer={(key) => setPreferredPayload((current) => current === key ? null : key)} /><div className="payloads-workspace-side"><div className="payloads-side-note"><Info size={16} /><p><strong>Independent optima.</strong> The backend returns one best window for each fixed duration. This page exposes their trade-off; it does not invent a conflict-free reschedule.</p></div><Link className="payloads-live-link" href="/tracker"><Satellite size={16} /> View live mission <ExternalLink size={14} /></Link></div></div><ConflictList rows={rows} conflicts={conflicts} preferred={preferredPayload} /><ComparisonTable rows={rows} conflicts={conflicts} preferred={preferredPayload} onSelect={setSelectedPayload} /><WindowEvidence row={selectedRow} bestMinute={result.best_time_instance.minute_offset} /><HandoffActions result={result} config={config} preferred={preferredPayload} selected={selectedPayload} /></div>}</div><footer className="analytics-footer payloads-footer site-shell"><span className="analytics-footer-logo">ORBIQT</span><span>Make every contact minute count.</span><Link href="/#cta">Book a Demo <span aria-hidden="true">→</span></Link></footer></main></div>;
}
