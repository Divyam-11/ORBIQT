"use client";

import dynamic from "next/dynamic";
import { Compass, MapPin, Orbit, RotateCcw } from "lucide-react";
import type { LinkBudgetConfig, LiveOrbitResponse } from "@/lib/api/types";
import type { TrackerConnectionState } from "@/lib/tracker/types";

const CONNECTION_LABEL: Record<TrackerConnectionState, string> = {
  connecting: "Connecting",
  live: "Live feed",
  reconnecting: "Reconnecting",
  stale: "Stale fix",
  offline: "Offline",
};

const CesiumOrbitGlobe = dynamic(() => import("./CesiumOrbitGlobe"), {
  ssr: false,
  loading: () => (
    <div className="tracker-globe-placeholder" role="status" aria-live="polite">
      <Orbit className="tracker-globe-placeholder-icon" size={28} />
      <strong>Preparing the orbital view</strong>
      <span>Loading the local Earth imagery and WebGL scene.</span>
    </div>
  ),
});

export default function OrbitGlobe({
  data,
  config,
  cameraKey,
  connection,
  onReset,
}: {
  data?: LiveOrbitResponse;
  config: LinkBudgetConfig;
  cameraKey: string;
  connection: TrackerConnectionState;
  onReset: () => void;
}) {
  const isVisible = Boolean(data && data.current_position.elevation_deg > 0);
  return (
    <section className="tracker-globe-card" aria-labelledby="tracker-globe-title">
      <div className="tracker-globe-heading">
        <div>
          <div className="eyebrow">LIVE SPATIAL VIEW</div>
          <h2 id="tracker-globe-title">Where the link is now<span className="dot">.</span></h2>
        </div>
        <span className={`tracker-connection tracker-connection-${connection}`}><i /> {CONNECTION_LABEL[connection]}</span>
      </div>
      <div className="tracker-globe-frame">
        <CesiumOrbitGlobe data={data} config={config} cameraKey={cameraKey} />
        <div className="tracker-globe-overlay tracker-globe-overlay-top" aria-hidden="true">
          {data && <span><Orbit size={14} /> 90 min trajectory</span>}
          <span><MapPin size={14} /> {data ? (isVisible ? "Line of sight" : "Below horizon") : "Awaiting live position"}</span>
        </div>
        <div className="tracker-globe-overlay tracker-globe-overlay-bottom">
          <button className="tracker-reset-view" type="button" onClick={onReset}><RotateCcw size={14} /> Reset view</button>
          <span className="tracker-globe-help"><Compass size={14} /> Drag to orbit · scroll to zoom</span>
        </div>
      </div>
      <p className="tracker-globe-caption"><span className="tracker-legend-dot tracker-legend-satellite" /> Selected satellite <span className="tracker-legend-dot tracker-legend-station" /> Ground station <span className="tracker-legend-line" /> Visible link</p>
    </section>
  );
}
