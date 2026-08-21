"use client";

import dynamic from "next/dynamic";
import { Compass, Globe2, Orbit } from "lucide-react";

import type { FrameSatellite, Link, Station } from "@/lib/cpss/types";

const ConstellationGlobe = dynamic(() => import("./ConstellationGlobe"), {
  ssr: false,
  loading: () => (
    <div className="cpss-globe-placeholder" role="status" aria-live="polite">
      <Globe2 size={28} />
      <strong>Preparing the constellation view</strong>
      <span>Loading local Earth imagery and the WebGL scene.</span>
    </div>
  ),
});

/** Decision states shown on the globe, in the order the legend reads. */
const LEGEND = [
  { key: "transmitting", label: "Downlinking" },
  { key: "leader", label: "ISL leader" },
  { key: "sensing", label: "Sensing" },
  { key: "contact", label: "In contact" },
  { key: "idle", label: "Idle" },
] as const;

export default function ConstellationView({
  satellites,
  links,
  stations,
  selectedNoradId,
  onSelect,
  timestamp,
  stepLabel,
}: {
  satellites: FrameSatellite[];
  links: Link[];
  stations: Station[];
  selectedNoradId: number | null;
  onSelect: (noradId: number) => void;
  timestamp: string | null;
  stepLabel: string;
}) {
  const transmitting = satellites.filter((satellite) => satellite.transmitting).length;
  const inContact = satellites.filter((satellite) => satellite.visible).length;

  return (
    <section className="cpss-globe-card surface" aria-labelledby="cpss-globe-title">
      <div className="cpss-section-heading">
        <div>
          <div className="eyebrow">LIVE CONSTELLATION</div>
          <h2 id="cpss-globe-title">
            Watch the fleet decide<span className="dot">.</span>
          </h2>
        </div>
        <span className="cpss-status-pill is-contact">
          <i /> {stepLabel}
        </span>
      </div>

      <div className="cpss-globe-frame">
        <ConstellationGlobe
          satellites={satellites}
          links={links}
          stations={stations}
          selectedNoradId={selectedNoradId}
          onSelect={onSelect}
        />
        <div className="cpss-globe-overlay cpss-globe-overlay-top" aria-hidden="true">
          <span>
            <Orbit size={14} /> {satellites.length} spacecraft · {links.length} ISL pairs ·{" "}
            {stations.length} {stations.length === 1 ? "station" : "stations"}
          </span>
          <span>{timestamp ? `${timestamp.slice(0, 19).replace("T", " ")} UTC` : "Awaiting first frame"}</span>
        </div>
        <div className="cpss-globe-overlay cpss-globe-overlay-bottom">
          <span className="cpss-globe-counts">
            {transmitting} downlinking · {inContact} in contact
          </span>
          <span className="cpss-globe-help">
            <Compass size={14} /> Drag to orbit · scroll to zoom · click a satellite
          </span>
        </div>
      </div>

      <p className="cpss-globe-legend">
        {LEGEND.map((entry) => (
          <span key={entry.key}>
            <i className={`cpss-legend-dot is-${entry.key}`} /> {entry.label}
          </span>
        ))}
      </p>
    </section>
  );
}
