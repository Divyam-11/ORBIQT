"use client";

import { Radio, Signal, Sparkles } from "lucide-react";

import type { GateActivity, Totals } from "@/lib/cpss/types";

/**
 * Whether each gate was a decision factor over a whole run.
 *
 * A mean cannot answer this. The defect that motivated the corrected
 * checkpoint was two gates sitting at a constant: their means looked
 * unremarkable while their standard deviation was under 0.001 and forcing
 * either from 0 to 1 changed two decisions in twenty-five hundred. So this
 * panel reports the spread and the observed range, and calls a gate dead when
 * it never moved — which is the only reading that would have caught it.
 */

type GateSpec = {
  key: "semantic" | "channel" | "coordination";
  symbol: string;
  label: string;
  question: string;
  icon: typeof Sparkles;
};

const GATES: readonly GateSpec[] = [
  { key: "semantic", symbol: "gS", label: "Semantic", question: "Worth the energy?", icon: Sparkles },
  { key: "channel", symbol: "gC", label: "Channel", question: "Link good enough?", icon: Signal },
  {
    key: "coordination",
    symbol: "gN",
    label: "Coordination",
    question: "Does the team already have it?",
    icon: Radio,
  },
] as const;

/** A gate is live when it varies enough to move a decision boundary. */
const ACTIVE_STD = 1e-3;

function format(value: number) {
  return value.toFixed(3);
}

export default function GateActivityPanel({ totals }: { totals: Totals }) {
  const activity = totals.gate_activity;
  if (!activity) return null;

  const decisions = totals.steps * totals.fleet_size;
  const readings = GATES.map((gate) => ({ gate, reading: activity[gate.key] })).filter(
    (entry): entry is { gate: GateSpec; reading: GateActivity } => Boolean(entry.reading),
  );
  if (!readings.length) return null;

  const dead = readings.filter(({ reading }) => !reading.active || reading.std <= ACTIVE_STD);

  return (
    <section className="cpss-gate-activity surface" aria-labelledby="cpss-gate-activity-title">
      <div className="cpss-section-heading">
        <div>
          <div className="eyebrow">GATE ACTIVITY</div>
          <h2 id="cpss-gate-activity-title">
            Did every gate decide<span className="dot">?</span>
          </h2>
          <p className="cpss-control-intro">
            Across {decisions.toLocaleString()} agent-steps. A gate that never moves is not a
            factor, whatever its average says — so the spread is what settles it.
          </p>
        </div>
        <span className={`cpss-status-pill ${dead.length ? "is-idle" : "is-contact"}`}>
          <i /> {dead.length ? `${dead.length} frozen` : "all three live"}
        </span>
      </div>

      <div className="cpss-gate-activity-grid">
        {readings.map(({ gate, reading }) => {
          const live = reading.active && reading.std > ACTIVE_STD;
          const Icon = gate.icon;
          const spread = Math.max(0, Math.min(1, reading.max - reading.min));
          return (
            <article key={gate.key} className="cpss-gate-activity-item" data-live={live}>
              <header>
                <Icon size={15} aria-hidden="true" />
                <span className="cpss-gate-activity-symbol">{gate.symbol}</span>
                <span className="cpss-gate-activity-label">{gate.label}</span>
                <span className={`cpss-gate-activity-verdict ${live ? "is-live" : "is-frozen"}`}>
                  {live ? "live" : "frozen"}
                </span>
              </header>
              <p className="cpss-gate-activity-question">{gate.question}</p>
              {/* The bar shows the range the gate actually occupied, positioned
                  where it sat. A frozen gate collapses to a sliver. */}
              <div
                className="cpss-gate-activity-track"
                role="img"
                aria-label={`${gate.label} ranged from ${format(reading.min)} to ${format(reading.max)}`}
              >
                <span
                  className="cpss-gate-activity-span"
                  style={{
                    left: `${Math.max(0, Math.min(1, reading.min)) * 100}%`,
                    width: `${Math.max(spread * 100, 1.5)}%`,
                  }}
                />
                <span
                  className="cpss-gate-activity-mean"
                  style={{ left: `${Math.max(0, Math.min(1, reading.mean)) * 100}%` }}
                />
              </div>
              <dl className="cpss-gate-activity-stats">
                <div>
                  <dt>mean</dt>
                  <dd>{format(reading.mean)}</dd>
                </div>
                <div>
                  <dt>std</dt>
                  <dd>{format(reading.std)}</dd>
                </div>
                <div>
                  <dt>range</dt>
                  <dd>
                    {format(reading.min)}–{format(reading.max)}
                  </dd>
                </div>
                <div>
                  <dt>open</dt>
                  <dd>{reading.open_rate.toFixed(1)}%</dd>
                </div>
              </dl>
            </article>
          );
        })}
      </div>
    </section>
  );
}
