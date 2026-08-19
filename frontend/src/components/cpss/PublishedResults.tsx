"use client";

import { BookOpen, Cpu, GitCompareArrows, Layers, TrendingUp } from "lucide-react";

import SpotlightCard from "@/components/SpotlightCard";
import results from "@/lib/cpss/published-results.json";

/**
 * Published CPSS results, rendered from the packaged results document.
 *
 * These are the paper's benchmark numbers, kept separate from the live fleet
 * run above so it stays clear which figures come from the operator's own
 * satellites and which come from the published evaluation.
 */

type TableRow = Record<string, unknown> & { highlight?: boolean };

/**
 * Renders a published figure at its own precision.
 *
 * The source values already carry the significance the paper reports, so they
 * are shown as written rather than padded to a fixed number of decimals.
 */
function cell(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value !== "number") return String(value);
  if (Number.isInteger(value)) return value.toLocaleString();
  return value.toLocaleString(undefined, { maximumFractionDigits: 3 });
}

function DataTable({
  caption,
  columns,
  rows,
  keys,
}: {
  caption: string;
  columns: string[];
  rows: TableRow[];
  keys: string[];
}) {
  return (
    <div className="cpss-table-scroll">
      <table className="cpss-table cpss-table-compact">
        <caption className="cpss-table-caption">{caption}</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className={row.highlight ? "is-highlight" : undefined}>
              {keys.map((key, position) =>
                position === 0 ? (
                  <th key={key} scope="row">
                    {cell(row[key])}
                  </th>
                ) : (
                  <td key={key}>{cell(row[key])}</td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function PublishedResults() {
  const { benchmark, ablations, lambdaSweep, scalability, transfer, theorems, efficiency, robustness, conditionalIndependence } =
    results;

  return (
    <div className="cpss-results">
      <section className="cpss-results-heading" data-scroll-reveal="up">
        <div className="eyebrow">PUBLISHED EVALUATION</div>
        <h2 className="display">
          How the scheduler was validated<span className="dot">.</span>
        </h2>
        <p>
          The figures below come from the paper&rsquo;s evaluation protocol, not from the live run
          above. They describe the same policy weights this page is serving.
        </p>
      </section>

      <div className="cpss-headline-grid" data-scroll-reveal="up">
        <SpotlightCard className="cpss-headline-card" spotlightColor="rgba(242, 121, 27, 0.15)">
          <TrendingUp size={18} aria-hidden="true" />
          <strong>{benchmark.rows.find((row) => row.highlight)?.voiPerJoule ?? "—"}</strong>
          <span>VoI per Joule</span>
          <small>4.0× the always-transmit baseline at 11.6</small>
        </SpotlightCard>
        <SpotlightCard className="cpss-headline-card" spotlightColor="rgba(101, 214, 146, 0.15)">
          <Layers size={18} aria-hidden="true" />
          <strong>{benchmark.rows.find((row) => row.highlight)?.pcr ?? "—"}%</strong>
          <span>Priority capture</span>
          <small>vs 19.1% for the strongest non-factorized ablation</small>
        </SpotlightCard>
        <SpotlightCard className="cpss-headline-card" spotlightColor="rgba(242, 121, 27, 0.15)">
          <Cpu size={18} aria-hidden="true" />
          <strong>{efficiency.reductionFactor}×</strong>
          <span>Fewer parameters</span>
          <small>
            {(efficiency.cpssParameters / 1e6).toFixed(2)}M against{" "}
            {(efficiency.monolithicParameters / 1e6).toFixed(1)}M monolithic
          </small>
        </SpotlightCard>
        <SpotlightCard className="cpss-headline-card" spotlightColor="rgba(101, 214, 146, 0.15)">
          <GitCompareArrows size={18} aria-hidden="true" />
          <strong>p = {robustness.wilcoxonP.toFixed(4)}</strong>
          <span>Wilcoxon signed-rank</span>
          <small>Rank 1 on every one of {robustness.seeds} training seeds</small>
        </SpotlightCard>
      </div>

      <SpotlightCard className="cpss-results-card" spotlightColor="rgba(242, 121, 27, 0.12)">
        <div className="cpss-section-heading">
          <div>
            <div className="eyebrow">LEO BENCHMARK</div>
            <h3>
              Ten methods, one protocol<span className="dot">.</span>
            </h3>
          </div>
        </div>
        <DataTable
          caption={benchmark.caption}
          columns={benchmark.columns}
          rows={benchmark.rows as TableRow[]}
          keys={["method", "score", "voiPerJoule", "totalVoi", "tx", "battery", "pcr", "rank"]}
        />
      </SpotlightCard>

      <div className="cpss-results-pair">
        <SpotlightCard className="cpss-results-card" spotlightColor="rgba(101, 214, 146, 0.12)">
          <div className="cpss-section-heading">
            <div>
              <div className="eyebrow">GATE ABLATIONS</div>
              <h3>
                Every gate is irreducible<span className="dot">.</span>
              </h3>
            </div>
          </div>
          <DataTable
            caption={ablations.caption}
            columns={["Variant", "VoI/J", "PCR (%)", "Composite"]}
            rows={ablations.rows as TableRow[]}
            keys={["variant", "voiPerJoule", "pcr", "composite"]}
          />
        </SpotlightCard>

        <SpotlightCard className="cpss-results-card" spotlightColor="rgba(242, 121, 27, 0.12)">
          <div className="cpss-section-heading">
            <div>
              <div className="eyebrow">OPERATING POINT</div>
              <h3>
                Choosing lambda<span className="dot">.</span>
              </h3>
            </div>
          </div>
          <DataTable
            caption={lambdaSweep.caption}
            columns={["lambda", "Score", "VoI/J", "Total VoI", "PCR (%)", "TX"]}
            rows={lambdaSweep.rows as TableRow[]}
            keys={["lambda", "score", "voiPerJoule", "totalVoi", "pcr", "tx"]}
          />
        </SpotlightCard>
      </div>

      <SpotlightCard className="cpss-results-card" spotlightColor="rgba(101, 214, 146, 0.12)">
        <div className="cpss-section-heading">
          <div>
            <div className="eyebrow">SCALABILITY</div>
            <h3>
              Zero-shot across constellation sizes<span className="dot">.</span>
            </h3>
          </div>
        </div>
        <DataTable
          caption={scalability.caption}
          columns={["N", "Score", "VoI/J", "Total VoI", "PCR (%)", "TX/agent", "ISL"]}
          rows={scalability.rows as TableRow[]}
          keys={["n", "score", "voiPerJoule", "totalVoi", "pcr", "txPerAgent", "isl"]}
        />
      </SpotlightCard>

      <section className="cpss-transfer" data-scroll-reveal="up">
        <div className="cpss-section-heading">
          <div>
            <div className="eyebrow">ZERO-SHOT TRANSFER</div>
            <h3>
              The same weights, three other domains<span className="dot">.</span>
            </h3>
            <p className="cpss-transfer-intro">
              A single policy trained only on the LEO simulator, applied without retraining across
              six orders of magnitude of inter-agent distance. The dominant gate shifts predictably
              with the channel statistics.
            </p>
          </div>
        </div>
        <div className="cpss-transfer-grid">
          {transfer.map((domain) => (
            <SpotlightCard
              className="cpss-transfer-card"
              key={domain.domain}
              spotlightColor="rgba(242, 121, 27, 0.12)"
            >
              <header>
                <strong>{domain.domain}</strong>
                <small>{domain.setting}</small>
              </header>
              <p className="cpss-transfer-headline">{domain.headline}</p>
              <p className="cpss-transfer-gate">{domain.dominantGate}</p>
              <DataTable
                caption=""
                columns={domain.columns}
                rows={domain.rows as TableRow[]}
                keys={Object.keys(domain.rows[0]).filter((key) => key !== "highlight")}
              />
            </SpotlightCard>
          ))}
        </div>
      </section>

      <section className="cpss-theory" data-scroll-reveal="up">
        <div className="cpss-section-heading">
          <div>
            <div className="eyebrow">THEORETICAL FOUNDATION</div>
            <h3>
              Why the factorization is principled<span className="dot">.</span>
            </h3>
          </div>
        </div>
        <div className="cpss-theory-grid">
          {theorems.map((theorem) => (
            <SpotlightCard
              className="cpss-theory-card"
              key={theorem.id}
              spotlightColor="rgba(101, 214, 146, 0.12)"
            >
              <BookOpen size={16} aria-hidden="true" />
              <strong>{theorem.id}</strong>
              <em>{theorem.name}</em>
              <p>{theorem.claim}</p>
              <small>{theorem.proof}</small>
            </SpotlightCard>
          ))}
        </div>
        <div className="cpss-ci-strip">
          <div>
            <span>Measured conditional multi-information</span>
            <strong>{conditionalIndependence.epsilonCi} nats</strong>
          </div>
          {conditionalIndependence.pairs.map((pair) => (
            <div key={pair.pair}>
              <span>{pair.pair}</span>
              <strong>
                {pair.observed.toFixed(3)} <em>vs {pair.shuffle.toFixed(3)} shuffled</em>
              </strong>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
