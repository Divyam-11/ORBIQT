"use client";

import { AlertCircle, Activity, CheckCircle2, Info, Radio } from "lucide-react";
import type { TrackerEvent } from "@/lib/tracker/types";

const ICONS = {
  info: Info,
  success: CheckCircle2,
  warning: AlertCircle,
  error: AlertCircle,
} as const;

export default function ActivityFeed({ events }: { events: TrackerEvent[] }) {
  return (
    <section className="tracker-activity-card" aria-labelledby="tracker-activity-title">
      <div className="tracker-section-heading">
        <div>
          <div className="eyebrow">ACTIVITY</div>
          <h2 id="tracker-activity-title">What the link is doing<span className="dot">.</span></h2>
        </div>
        <span className="tracker-section-aside"><Activity size={15} /> Live transitions only</span>
      </div>
      {events.length ? (
        <ol className="tracker-event-list">
          {events.map((event) => {
            const Icon = ICONS[event.severity];
            return (
              <li className={`tracker-event tracker-event-${event.severity}`} key={event.id}>
                <span className="tracker-event-icon" aria-hidden="true"><Icon size={16} /></span>
                <div className="tracker-event-copy">
                  <div><strong>{event.title}</strong><time dateTime={event.at}>{new Date(event.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time></div>
                  <p>{event.detail}</p>
                </div>
              </li>
            );
          })}
        </ol>
      ) : (
        <div className="tracker-activity-empty"><Radio size={18} /><span>Events will appear when the first live-orbit request completes.</span></div>
      )}
    </section>
  );
}
