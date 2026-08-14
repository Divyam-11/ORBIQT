"use client";

import { ArrowUpRight, CalendarClock, Check, CircleAlert, Play, RefreshCw, Satellite } from "lucide-react";
import type { SimulatePassResponse } from "@/lib/api/types";
import { isWindowAvailable } from "@/lib/api/types";
import { PAYLOADS, passBounds, windowEndOffset, type PayloadKey } from "@/lib/analytics/derivations";
import { formatDuration, formatNumber, formatUtc } from "@/lib/analytics/formatters";
import SpecularButton from "@/components/SpecularButton";

export default function NextPassTimeline({
  result,
  isRunning,
  onRun,
  onOpenPayload,
}: {
  result?: SimulatePassResponse;
  isRunning: boolean;
  onRun: () => void;
  onOpenPayload: (payload: PayloadKey) => void;
}) {
  const bounds = result ? passBounds(result.pass_data) : null;
  const passDuration = bounds?.duration ?? 0;
  return (
    <section className="tracker-pass-card" aria-labelledby="tracker-pass-title">
      <div className="tracker-section-heading">
        <div>
          <div className="eyebrow">NEXT CONTACT</div>
          <h2 id="tracker-pass-title">Plan the next usable pass<span className="dot">.</span></h2>
        </div>
        {!result && <SpecularButton type="button" size="sm" className="tracker-pass-button" disabled={isRunning} onClick={onRun}>{isRunning ? <><RefreshCw size={15} className="spin" /> Calculating</> : <><Play size={15} fill="currentColor" /> Calculate next pass</>}</SpecularButton>}
        {result && <span className="tracker-pass-ready"><Check size={15} /> Pass model ready</span>}
      </div>
      {result && bounds ? (
        <>
          <div className="tracker-pass-summary">
            <div><CalendarClock size={16} /><span>{formatUtc(bounds.start)} UTC → {formatUtc(bounds.end)} UTC</span><small>{formatDuration(passDuration)} above the 10° analysis mask</small></div>
            <div><Satellite size={16} /><span>{result.pass_id}</span><small>Best minute +{result.best_time_instance.minute_offset} · ordinal score {formatNumber(result.best_time_instance.rank_score, 3)}</small></div>
          </div>
          <div className="tracker-timeline" aria-label="Payload windows across the next pass">
            <div className="tracker-timeline-axis"><span>Contact begins</span><span>+{Math.max(bounds.maxOffset, 1)} min</span></div>
            <div className="tracker-timeline-track">
              <span className="tracker-timeline-progress" style={{ width: `${Math.min(100, Math.max(7, (result.best_time_instance.minute_offset / Math.max(bounds.maxOffset, 1)) * 100))}%` }} />
              {PAYLOADS.map((payload) => {
                const window = result.payload_windows[payload.key];
                if (!isWindowAvailable(window)) {
                  return <div className="tracker-window-unavailable" key={payload.key}><span>{payload.shortLabel}</span><small>Unavailable</small></div>;
                }
                const left = `${(window.start_minute_offset / Math.max(bounds.maxOffset, 1)) * 100}%`;
                const width = `${Math.max(6, (window.duration_mins / Math.max(bounds.maxOffset, 1)) * 100)}%`;
                return (
                  <button className={`tracker-window tracker-window-${payload.key}`} type="button" key={payload.key} style={{ left, width }} onClick={() => onOpenPayload(payload.key)} title={`Open ${payload.label} in Analytics`}>
                    <span>{payload.shortLabel}</span><small>+{window.start_minute_offset}–{windowEndOffset(window)} min</small><ArrowUpRight size={13} />
                  </button>
                );
              })}
            </div>
            <div className="tracker-timeline-footer"><span>Below horizon</span><span>Best predicted minute <b>+{result.best_time_instance.minute_offset}</b></span><span>Above horizon</span></div>
          </div>
          <div className="tracker-payload-links">
            {PAYLOADS.map((payload) => {
              const available = isWindowAvailable(result.payload_windows[payload.key]);
              return <button type="button" key={payload.key} onClick={() => onOpenPayload(payload.key)} disabled={!available} className={available ? "" : "is-disabled"}><span className="tracker-payload-code">{payload.shortLabel}</span><span>{payload.label}</span>{available ? <ArrowUpRight size={14} /> : <CircleAlert size={14} />}</button>;
            })}
          </div>
        </>
      ) : (
        <div className="tracker-pass-empty"><CalendarClock size={22} /><div><strong>No cached pass for this mission yet.</strong><span>Run the backend pass solver to see the next contact and payload windows. The result is shared with Analytics.</span></div><SpecularButton type="button" size="sm" className="tracker-pass-button" disabled={isRunning} onClick={onRun}>{isRunning ? <><RefreshCw size={15} className="spin" /> Calculating</> : <><Play size={15} fill="currentColor" /> Calculate next pass</>}</SpecularButton></div>
      )}
    </section>
  );
}
