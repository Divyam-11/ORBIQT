"use client";

import { Activity, CheckCircle2, Sparkles } from "lucide-react";

import { formatUtc } from "@/lib/analytics/formatters";
import type { PlaybackLogEntry } from "@/lib/simulator/types";

export default function PlaybackLog({ entries }: { entries: PlaybackLogEntry[] }) {
  return (
    <section className="simulator-log surface" aria-labelledby="simulator-log-title">
      <div className="simulator-section-heading">
        <div><div className="eyebrow">REPLAY LOG</div><h2 id="simulator-log-title">Follow the scored minutes<span className="dot">.</span></h2></div>
        <span className="simulator-log-note"><Activity size={14} /> Derived from this pass</span>
      </div>
      <p className="simulator-log-intro">The backend ranked the complete pass before playback. These entries show what the playhead has reached; they are not new model requests.</p>
      {entries.length ? (
        <ol className="simulator-log-list">
          {entries.map((entry) => (
            <li key={entry.id} className={`simulator-log-entry is-${entry.event}`}>
              <span className="simulator-log-icon" aria-hidden="true">{entry.event === "best" ? <Sparkles size={15} /> : entry.event === "window" ? <CheckCircle2 size={15} /> : <Activity size={15} />}</span>
              <div><strong>{entry.detail}</strong><span>Offset +{entry.minute.minute_offset} · {formatUtc(entry.minute.timestamp)} UTC</span></div>
            </li>
          ))}
        </ol>
      ) : <div className="simulator-log-empty"><Activity size={18} /> Play or scrub the pass to build the replay view.</div>}
    </section>
  );
}
