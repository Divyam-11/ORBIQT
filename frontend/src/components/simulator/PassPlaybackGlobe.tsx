"use client";

import dynamic from "next/dynamic";
import { Compass, MapPinned, RotateCcw } from "lucide-react";

import type { LinkBudgetConfig, PassMinute, WindowResult } from "@/lib/api/types";

const CesiumPassPlaybackGlobe = dynamic(() => import("./CesiumPassPlaybackGlobe"), {
  ssr: false,
  loading: () => (
    <div className="simulator-globe-placeholder" role="status" aria-live="polite">
      <MapPinned size={28} />
      <strong>Preparing the pass track</strong>
      <span>Loading the local Earth imagery and WebGL scene.</span>
    </div>
  ),
});

export default function PassPlaybackGlobe({ passData, config, currentIndex, selectedWindow, cameraKey, onReset }: { passData: PassMinute[]; config: LinkBudgetConfig; currentIndex: number; selectedWindow?: WindowResult; cameraKey: string; onReset: () => void }) {
  const current = passData[currentIndex];
  return (
    <section className="simulator-globe-card surface" aria-labelledby="simulator-globe-title">
      <div className="simulator-section-heading">
        <div><div className="eyebrow">PASS GROUND TRACK</div><h2 id="simulator-globe-title">See the playhead in orbit context<span className="dot">.</span></h2></div>
        <span className="simulator-track-status"><i /> {current ? `Offset +${current.minute_offset} min` : "Waiting for pass"}</span>
      </div>
      <div className="simulator-globe-frame">
        <CesiumPassPlaybackGlobe passData={passData} config={config} currentIndex={currentIndex} selectedWindow={selectedWindow} cameraKey={cameraKey} />
        <div className="simulator-globe-overlay simulator-globe-overlay-top" aria-hidden="true"><span><MapPinned size={14} /> Sub-satellite ground track</span><span>{current ? `${current.sat_lat.toFixed(2)}°, ${current.sat_lon.toFixed(2)}°` : "No coordinate"}</span></div>
        <div className="simulator-globe-overlay simulator-globe-overlay-bottom"><button className="simulator-reset-view" type="button" onClick={onReset}><RotateCcw size={14} /> Reset view</button><span className="simulator-globe-help"><Compass size={14} /> Drag to orbit · scroll to zoom</span></div>
      </div>
      <p className="simulator-globe-caption"><span className="simulator-legend-dot simulator-legend-track" /> Full pass <span className="simulator-legend-dot simulator-legend-current" /> Current minute <span className="simulator-legend-dot simulator-legend-station" /> Ground station <small>Altitude is not returned by this endpoint.</small></p>
    </section>
  );
}
