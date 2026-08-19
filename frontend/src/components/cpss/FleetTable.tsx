"use client";

import { BatteryWarning, Radio } from "lucide-react";

import { decisionState, type FrameSatellite, type SatelliteReport } from "@/lib/cpss/types";

/**
 * Per-satellite state for the operator's own fleet.
 *
 * While a run is live this shows the current decision; once the run reports,
 * the cumulative columns carry the scheduling outcome per spacecraft.
 */
export default function FleetTable({
  satellites,
  reports,
  selectedNoradId,
  onSelect,
}: {
  satellites: FrameSatellite[];
  reports: SatelliteReport[];
  selectedNoradId: number | null;
  onSelect: (noradId: number) => void;
}) {
  const reportByNorad = new Map(reports.map((entry) => [entry.norad_id, entry]));

  return (
    <section className="cpss-fleet-card surface" aria-labelledby="cpss-fleet-title">
      <div className="cpss-section-heading">
        <div>
          <div className="eyebrow">YOUR FLEET</div>
          <h2 id="cpss-fleet-title">
            Scheduling outcome per spacecraft<span className="dot">.</span>
          </h2>
        </div>
      </div>

      <div className="cpss-table-scroll">
        <table className="cpss-table">
          <thead>
            <tr>
              <th scope="col">Satellite</th>
              <th scope="col">State</th>
              <th scope="col">gS</th>
              <th scope="col">gC</th>
              <th scope="col">gN</th>
              <th scope="col">Elev.</th>
              <th scope="col">Battery</th>
              <th scope="col">TX</th>
              <th scope="col">VoI</th>
              <th scope="col">PCR</th>
            </tr>
          </thead>
          <tbody>
            {satellites.map((satellite) => {
              // Prefer the final report once it lands, and fall back to the
              // running totals that arrive with each frame during a run.
              const report = reportByNorad.get(satellite.norad_id);
              const running = report ?? satellite.cumulative ?? null;
              const state = decisionState(satellite);
              const selected = satellite.norad_id === selectedNoradId;
              return (
                <tr
                  key={satellite.norad_id}
                  className={selected ? "is-selected" : undefined}
                  onClick={() => onSelect(satellite.norad_id)}
                  tabIndex={0}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      onSelect(satellite.norad_id);
                    }
                  }}
                  aria-selected={selected}
                >
                  <th scope="row">
                    <strong>{satellite.name}</strong>
                    <small>
                      {satellite.instrument} · {satellite.norad_id}
                    </small>
                  </th>
                  <td>
                    <span className={`cpss-state-chip is-${state}`}>
                      <i />
                      {state === "transmitting"
                        ? "Downlink"
                        : state === "leader"
                          ? "Leader"
                          : state === "sensing"
                            ? "Sensing"
                            : state === "contact"
                              ? "Contact"
                              : state === "dead"
                                ? "Offline"
                                : "Idle"}
                    </span>
                  </td>
                  <td className={satellite.gates.semantic >= 0.5 ? "is-open" : undefined}>
                    {satellite.gates.semantic.toFixed(2)}
                  </td>
                  <td className={satellite.gates.channel >= 0.5 ? "is-open" : undefined}>
                    {satellite.gates.channel.toFixed(2)}
                  </td>
                  <td className={satellite.gates.coordination >= 0.5 ? "is-open" : undefined}>
                    {satellite.gates.coordination.toFixed(2)}
                  </td>
                  <td>{satellite.elevation_deg.toFixed(1)}°</td>
                  <td>
                    {satellite.battery_wh < 20 && <BatteryWarning size={12} aria-hidden="true" />}{" "}
                    {satellite.battery_wh.toFixed(1)}
                  </td>
                  <td>{running ? running.transmissions : "—"}</td>
                  <td>{running ? running.total_voi.toFixed(0) : "—"}</td>
                  <td>
                    {running && running.priority_opportunities > 0
                      ? `${running.priority_capture_rate.toFixed(0)}%`
                      : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="cpss-table-note">
        <Radio size={13} aria-hidden="true" /> Gate columns show the live probability each factor
        assigns; a downlink needs all three simultaneously open. Cumulative columns populate when the
        run progresses, and settle to the final report when it lands.
      </p>
    </section>
  );
}
