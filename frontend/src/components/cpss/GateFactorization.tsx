"use client";

import { Radio, Satellite, Signal, Sparkles } from "lucide-react";

import type { FrameSatellite } from "@/lib/cpss/types";

/**
 * Live view of the three-gate product for one satellite.
 *
 * The scheduler transmits only when all three gates are simultaneously open,
 * so showing each factor beside their product makes the decision legible:
 * whichever bar is shortest is the reason the packet was or was not sent.
 */

type GateSpec = {
  key: "semantic" | "channel" | "coordination";
  symbol: string;
  label: string;
  question: string;
  icon: typeof Sparkles;
};

const GATES: readonly GateSpec[] = [
  {
    key: "semantic",
    symbol: "gS",
    label: "Semantic",
    question: "Worth the energy?",
    icon: Sparkles,
  },
  {
    key: "channel",
    symbol: "gC",
    label: "Channel",
    question: "Link good enough?",
    icon: Signal,
  },
  {
    key: "coordination",
    symbol: "gN",
    label: "Coordination",
    question: "Peer already sending?",
    icon: Radio,
  },
] as const;

function percent(value: number) {
  return `${(Math.max(0, Math.min(1, value)) * 100).toFixed(1)}%`;
}

/**
 * Explains why the product fired or did not.
 *
 * When the spacecraft is outside a contact window there is no link to gate at
 * all, so that physical fact is reported instead of whichever gate happens to
 * carry the numerically smallest probability.
 */
function explainDecision(satellite: FrameSatellite): string {
  if (!satellite.alive) {
    return "This spacecraft has depleted its battery and is no longer scheduling.";
  }
  if (!satellite.visible) {
    return "No ground-station contact window is open, so the channel gate (gC) cannot admit a downlink regardless of content.";
  }

  const closed = GATES.filter((gate) => satellite.gates[gate.key] < 0.5);
  if (!closed.length) {
    return "All three gates are open — the product-of-experts fires and the packet goes out.";
  }
  if (closed.length === 1) {
    const gate = closed[0];
    return `The ${gate.label.toLowerCase()} gate (${gate.symbol}) is holding this decision closed.`;
  }
  const names = closed.map((gate) => gate.symbol).join(" and ");
  return `${names} are both closed, so the product stays below the transmit threshold.`;
}

export default function GateFactorization({ satellite }: { satellite: FrameSatellite | null }) {
  if (!satellite) {
    return (
      <div className="cpss-gate-panel cpss-gate-panel-empty">
        <div className="cpss-section-heading">
          <div>
            <div className="eyebrow">GATE FACTORIZATION</div>
            <h2>
              Select a satellite<span className="dot">.</span>
            </h2>
          </div>
        </div>
        <p className="cpss-gate-empty-body">
          Pick a spacecraft on the globe or in the fleet table to watch its three gates decide.
        </p>
      </div>
    );
  }

  const explanation = explainDecision(satellite);

  return (
    <div className="cpss-gate-panel">
      <div className="cpss-section-heading">
        <div>
          <div className="eyebrow">GATE FACTORIZATION</div>
          <h2>
            {satellite.name}<span className="dot">.</span>
          </h2>
          <p className="cpss-gate-subtitle">
            {satellite.instrument} · imaging {satellite.tile_class || "unclassified"} · value{" "}
            {satellite.tile_voi.toFixed(0)}
          </p>
        </div>
        <span className={`cpss-status-pill is-${satellite.transmitting ? "transmitting" : satellite.visible ? "contact" : "idle"}`}>
          <i />
          {satellite.transmitting
            ? "Downlinking"
            : satellite.visible
              ? "In contact"
              : "No contact window"}
        </span>
      </div>

      <div className="cpss-gate-rows">
        {GATES.map((gate) => {
          const value = satellite.gates[gate.key];
          const Icon = gate.icon;
          const open = value >= 0.5;
          return (
            <div className={`cpss-gate-row ${open ? "is-open" : "is-closed"}`} key={gate.key}>
              <div className="cpss-gate-identity">
                <Icon size={15} aria-hidden="true" />
                <div>
                  <strong>
                    {gate.symbol} <span>{gate.label}</span>
                  </strong>
                  <small>{gate.question}</small>
                </div>
              </div>
              <div className="cpss-gate-meter" role="img" aria-label={`${gate.label} gate at ${percent(value)}`}>
                <span style={{ width: percent(value) }} />
              </div>
              <output className="cpss-gate-value">{percent(value)}</output>
            </div>
          );
        })}
      </div>

      <div className="cpss-gate-product">
        <div className="cpss-gate-product-expression">
          <span>gS</span>
          <em>×</em>
          <span>gC</span>
          <em>×</em>
          <span>gN</span>
          <em>=</em>
          <strong>{satellite.gates.product.toExponential(2)}</strong>
        </div>
        <p>{explanation}</p>
      </div>

      <dl className="cpss-gate-facts">
        <div>
          <dt>Ground-station elevation</dt>
          <dd>{satellite.elevation_deg.toFixed(1)}°</dd>
        </div>
        <div>
          <dt>Battery</dt>
          <dd>{satellite.battery_wh.toFixed(2)} Wh</dd>
        </div>
        <div>
          <dt>Illumination</dt>
          <dd>{satellite.eclipse ? "Eclipse" : "Sunlit"}</dd>
        </div>
        <div>
          <dt>ISL role</dt>
          <dd>
            <Satellite size={12} aria-hidden="true" /> {satellite.is_leader ? "Leader" : "Follower"}
          </dd>
        </div>
      </dl>
    </div>
  );
}
