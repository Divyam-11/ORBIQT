"use client";

import { CircuitBoard, Info, Play, RefreshCw, Satellite, Square } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import AsyncState from "@/components/shared/AsyncState";
import SpecularButton from "@/components/SpecularButton";
import SpotlightCard from "@/components/SpotlightCard";
import ConstellationView from "@/components/cpss/ConstellationView";
import FleetTable from "@/components/cpss/FleetTable";
import GateActivityPanel from "@/components/cpss/GateActivityPanel";
import GateFactorization from "@/components/cpss/GateFactorization";
import PublishedResults from "@/components/cpss/PublishedResults";
import { useCpssStatus, useCpssStream } from "@/hooks/useCpssStream";
import results from "@/lib/cpss/published-results.json";

/** Human-readable narration for each warm-up phase the server reports. */
const PHASE_COPY: Record<string, { title: string; body: string }> = {
  connecting: {
    title: "Opening the decision stream",
    body: "Connecting to the scheduling engine.",
  },
  loading: {
    title: "Loading the scheduling policy",
    body: "Resident weights and the frozen ResNet-18 backbone are being brought into memory. This happens once per server process.",
  },
  propagating: {
    title: "Propagating your fleet",
    body: "Orbital elements for every satellite on the profile are being advanced to the current epoch.",
  },
};

function StatBlock({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="cpss-stat">
      <span>{label}</span>
      <strong>{value}</strong>
      {hint && <small>{hint}</small>}
    </div>
  );
}

export default function CpssPageClient() {
  const { status, error: statusError } = useCpssStatus();
  const stream = useCpssStream();
  const [selectedNoradId, setSelectedNoradId] = useState<number | null>(null);

  const frame = stream.frame;
  const satellites = useMemo(() => frame?.satellites ?? [], [frame]);
  const profile = stream.profile;
  // The ground segment, not a single site: a satellite downlinks to whichever
  // station is best placed for it. Older payloads carry only the primary.
  const stations = useMemo(() => {
    if (!profile) return [];
    return profile.stations.length ? profile.stations : [profile.station];
  }, [profile]);

  // The inspector follows the operator's pick when they have made one, and
  // otherwise falls back to whichever satellite is currently downlinking, so
  // the gate panel always opens on a decision worth looking at.
  const selected = useMemo(() => {
    if (!satellites.length) return null;
    const picked = satellites.find((satellite) => satellite.norad_id === selectedNoradId);
    if (picked) return picked;
    return satellites.find((satellite) => satellite.transmitting) ?? satellites[0];
  }, [satellites, selectedNoradId]);

  const activeNoradId = selected?.norad_id ?? null;
  const totals = frame?.totals ?? stream.report?.totals ?? null;
  const isWarmingUp = ["connecting", "loading", "propagating"].includes(stream.phase);
  const isRunning = stream.phase === "streaming";
  const phaseCopy = PHASE_COPY[stream.phase];

  const stepLabel = frame
    ? `Step ${frame.step}${stream.plannedSteps ? ` of ${stream.plannedSteps}` : ""}`
    : isWarmingUp
      ? "Warming up"
      : "Idle";

  const statusPill = stream.phase === "error"
    ? "is-error"
    : isRunning
      ? "is-running"
      : stream.phase === "complete"
        ? "is-complete"
        : isWarmingUp
          ? "is-loading"
          : "is-idle";

  return (
    <div className="orbiqt-page cpss-page">
      <main id="cpss" className="cpss-main">
        <section className="cpss-heading site-shell" data-scroll-reveal="up" aria-labelledby="cpss-page-title">
          <div>
            <div className="eyebrow">CHANNEL-PREDICTIVE SEMANTIC SCHEDULING</div>
            <h1 id="cpss-page-title" className="display">
              Three gates decide<span className="dot">.</span>
            </h1>
            <p>
              Every downlink answers three separate questions: is the observation worth the energy,
              is the link good enough to carry it, and is a neighbour already sending the same
              thing? CPSS keeps them factored — and runs them live against your own fleet.
            </p>
          </div>
          <div className="cpss-heading-status">
            <span className={`cpss-status-pill ${statusPill}`}>
              <i />{" "}
              {stream.phase === "error"
                ? "Engine unavailable"
                : isRunning
                  ? stepLabel
                  : stream.phase === "complete"
                    ? "Run complete"
                    : isWarmingUp
                      ? "Warming up"
                      : "Ready to run"}
            </span>
            <small>
              {status
                ? `Policy ${status.configuration.energy_penalty_lambda} lambda · ${status.configuration.step_seconds}s steps · ${status.configuration.isl_range_km.toLocaleString()} km ISL range`
                : statusError ?? "Reading engine configuration."}
            </small>
          </div>
        </section>

        <div className="site-shell cpss-content">
          <SpotlightCard className="cpss-control-panel" spotlightColor="rgba(242, 121, 27, 0.15)">
            <div className="cpss-section-heading">
              <div>
                <div className="eyebrow">MISSION CONTROL</div>
                <h2>
                  Run the policy on your fleet<span className="dot">.</span>
                </h2>
                <p className="cpss-control-intro">
                  {profile
                    ? `${profile.name} — ${profile.satellites.length} spacecraft downlinking to ${
                        (profile.stations.length || 1) > 1
                          ? `${profile.stations.length} ground stations`
                          : profile.station.name
                      }.`
                    : status
                      ? `Profile ${status.configuration.profile_id} is configured and ready.`
                      : "Reading the operator profile."}
                </p>
              </div>
              <div className="cpss-control-actions">
                {isRunning || isWarmingUp ? (
                  <button className="secondary-action" type="button" onClick={stream.stop}>
                    <Square size={15} /> Stop run
                  </button>
                ) : (
                  <SpecularButton
                    size="sm"
                    className="hero-specular"
                    onClick={stream.start}
                  >
                    {stream.phase === "complete" ? "Run again" : "Start scheduling run"}
                  </SpecularButton>
                )}
              </div>
            </div>

            {status && (
              <div className="cpss-stat-row">
                {/* Parameter counts belong to the published comparison below,
                    where they are attributed; this block reports the operational
                    state of the resident policy instead. */}
                <StatBlock
                  label="Policy"
                  value={
                    status.runtime.load_seconds !== null
                      ? `Resident · ${status.runtime.load_seconds.toFixed(1)}s load`
                      : "Loads on first run"
                  }
                  hint={`Frozen ResNet-18 and three gates on ${status.configuration.device}`}
                />
                <StatBlock
                  label="Gate temperature"
                  value={
                    Object.keys(status.runtime.gate_temperatures).length
                      ? Object.values(status.runtime.gate_temperatures)[0].toFixed(2)
                      : "0.30"
                  }
                  hint="Annealed training floor"
                />
                <StatBlock
                  label="Contact threshold"
                  value={`${status.configuration.elevation_threshold_deg}°`}
                  hint="Minimum elevation for downlink"
                />
                <StatBlock
                  label="Fleet elements"
                  value={status.fleet_seeded_at ? "Live TLE" : "Unavailable"}
                  hint={
                    status.fleet_seeded_at
                      ? `Seeded ${status.fleet_seeded_at.slice(0, 10)}`
                      : status.fleet_seed_error ?? "No fleet seed applied"
                  }
                />
              </div>
            )}
          </SpotlightCard>

          {stream.phase === "error" && (
            <AsyncState
              tone="error"
              icon={<Info size={21} />}
              title="The scheduling engine is unavailable"
              body={stream.error ?? "The decision stream could not be opened."}
              action={
                <button className="secondary-action" type="button" onClick={stream.start}>
                  <RefreshCw size={15} /> Try again
                </button>
              }
            />
          )}

          {isWarmingUp && !frame && (
            <AsyncState
              tone="loading"
              icon={<RefreshCw className="spin" size={20} />}
              title={phaseCopy?.title ?? "Preparing the run"}
              body={phaseCopy?.body ?? stream.detail}
            />
          )}

          {stream.phase === "idle" && (
            <AsyncState
              icon={<CircuitBoard size={21} />}
              title="No scheduling run yet"
              body="Start a run to load the trained policy and stream its decisions for every satellite attached to your profile. The first start loads the model, which takes a moment."
              action={
                <button className="secondary-action" type="button" onClick={stream.start}>
                  <Play size={15} /> Start scheduling run
                </button>
              }
            />
          )}

          {frame && (
            <>
              {totals && (
                <section className="cpss-live-totals" aria-label="Run totals so far">
                  <StatBlock
                    label="Value delivered"
                    value={totals.total_voi.toLocaleString()}
                    hint={`${totals.transmissions} downlinks`}
                  />
                  <StatBlock
                    label="VoI per Joule"
                    value={totals.voi_per_joule.toFixed(1)}
                    hint="Charged on imager + transmitter energy"
                  />
                  <StatBlock
                    label="Priority capture"
                    value={`${totals.priority_capture_rate.toFixed(1)}%`}
                    hint={`${totals.priority_captured} of ${totals.priority_opportunities} opportunities`}
                  />
                  <StatBlock
                    label="Fleet health"
                    value={`${totals.alive}/${totals.fleet_size} alive`}
                    hint={`Mean battery ${totals.mean_battery_wh.toFixed(1)} Wh`}
                  />
                </section>
              )}

              <div className="cpss-main-grid" data-scroll-reveal="up">
                <ConstellationView
                  satellites={satellites}
                  links={frame.links}
                  stations={stations}
                  selectedNoradId={activeNoradId}
                  onSelect={setSelectedNoradId}
                  timestamp={frame.timestamp}
                  stepLabel={stepLabel}
                />
                <SpotlightCard className="cpss-gate-card" spotlightColor="rgba(101, 214, 146, 0.14)">
                  <GateFactorization satellite={selected} />
                </SpotlightCard>
              </div>

              <GateActivityPanel totals={frame.totals} />

              <FleetTable
                satellites={satellites}
                reports={stream.report?.satellites ?? []}
                selectedNoradId={activeNoradId}
                onSelect={setSelectedNoradId}
              />
            </>
          )}

          {stream.phase === "complete" && stream.report && (
            <SpotlightCard className="cpss-report-card" spotlightColor="rgba(242, 121, 27, 0.14)">
              <div className="cpss-section-heading">
                <div>
                  <div className="eyebrow">RUN REPORT</div>
                  <h2>
                    {stream.report.totals.steps} decision steps on your fleet<span className="dot">.</span>
                  </h2>
                  <p className="cpss-control-intro">
                    Covering{" "}
                    {(
                      (stream.report.totals.steps * stream.report.step_seconds) /
                      3600
                    ).toFixed(1)}{" "}
                    hours of real orbital geometry for {stream.report.profile.satellites.length}{" "}
                    spacecraft against{" "}
                    {(stream.report.stations?.length ?? 1) > 1
                      ? `${stream.report.stations?.length} ground stations`
                      : stream.report.profile.station.name}
                    .
                  </p>
                </div>
              </div>
              <div className="cpss-stat-row">
                <StatBlock
                  label="Total value"
                  value={stream.report.totals.total_voi.toLocaleString()}
                  hint={`${stream.report.totals.sense_count} sensing events`}
                />
                <StatBlock
                  label="VoI per Joule"
                  value={stream.report.totals.voi_per_joule.toFixed(1)}
                  hint={`Published benchmark ${results.benchmark.rows.find((row) => row.highlight)?.voiPerJoule}`}
                />
                <StatBlock
                  label="Priority capture"
                  value={`${stream.report.totals.priority_capture_rate.toFixed(1)}%`}
                  hint={`Published benchmark ${results.benchmark.rows.find((row) => row.highlight)?.pcr}%`}
                />
                <StatBlock
                  label="Minimum battery"
                  value={`${stream.report.totals.min_battery_wh.toFixed(1)} Wh`}
                  hint="Across the whole fleet and run"
                />
              </div>
            </SpotlightCard>
          )}

          <PublishedResults />

          <section className="cpss-next-actions" aria-label="Next actions">
            <div>
              <div className="eyebrow">MISSION CONTEXT</div>
              <h2>
                Want the per-pass explanation<span className="dot">?</span>
              </h2>
              <p>
                The Simulator replays a single predicted pass minute by minute, and Analytics
                carries the SHAP receipt behind each ranking decision.
              </p>
            </div>
            <SpecularButton href="/simulator" size="sm" className="hero-specular">
              Open the pass simulator
            </SpecularButton>
          </section>
        </div>

        <footer className="analytics-footer cpss-footer site-shell">
          <span className="analytics-footer-logo">ORBIQT</span>
          <span>
            <Satellite size={13} aria-hidden="true" /> Factored scheduling. Interpretable by
            construction.
          </span>
          <Link href="/#cta">
            Book a Demo <span aria-hidden="true">→</span>
          </Link>
        </footer>
      </main>
    </div>
  );
}
