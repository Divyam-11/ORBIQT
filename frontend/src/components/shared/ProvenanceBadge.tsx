import { AlertTriangle, CheckCircle2, Info } from "lucide-react";

import type { PredictionProvenance, SourceProvenance } from "@/lib/api/types";

const INPUTS = [
  ["tle", "TLE"],
  ["weather", "Weather"],
  ["space_weather", "Space weather"],
] as const;

export function provenanceSourceName(source: string) {
  const names: Record<string, string> = {
    celestrak: "Celestrak",
    open_meteo_forecast: "Open-Meteo forecast",
    noaa_swpc: "NOAA SWPC",
    nominal_fallback: "Nominal fallback",
    cache: "Cached input",
    physics_only: "Physics engine",
    physics_fallback: "Physics fallback",
    pairwise_ranker: "Pairwise ranker",
  };
  return names[source] ?? source.replaceAll("_", " ");
}

function ageLabel(input: SourceProvenance) {
  if (input.age_seconds === null) return "Age unavailable";
  const seconds = Math.max(0, input.age_seconds);
  if (seconds < 60) return "Just retrieved";
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))} min old`;
  if (seconds < 48 * 3600) return `${Math.max(1, Math.round(seconds / 3600))} h old`;
  return `${Math.max(1, Math.round(seconds / (24 * 3600)))} days old`;
}

function inputNotice(label: string, input: SourceProvenance) {
  if (input.source === "nominal_fallback") return `${label} unavailable — nominal values used.`;
  if (input.freshness === "expired") return `${label} has expired — refresh is required.`;
  if (input.freshness === "stale") return `${label} is stale — ${ageLabel(input)}.`;
  if (input.degraded && input.detail) return `${label} degraded — ${input.detail}`;
  if (input.degraded) return `${label} is using a degraded input.`;
  return null;
}

function modelNotice(provenance: PredictionProvenance) {
  if (provenance.model.ranker_status === "retraining_for_new_roster") {
    return "Ranking withheld — the model is being retrained for this satellite and station roster.";
  }
  if (provenance.model.source === "physics_fallback") {
    return "Learned ranking unavailable — physical fallback ordering is being used.";
  }
  return null;
}

function citation(label: string, value: string) {
  if (!value) return null;
  if (/^https?:\/\//i.test(value)) {
    return <a href={value} target="_blank" rel="noreferrer">{label}</a>;
  }
  return <span>{label}: {value}</span>;
}

export default function ProvenanceBadge({ provenance }: { provenance: PredictionProvenance }) {
  const notices = INPUTS
    .map(([key, label]) => inputNotice(label, provenance[key]))
    .filter((notice): notice is string => Boolean(notice));
  const modelMessage = modelNotice(provenance);
  const isQuiet = provenance.overall_freshness === "fresh" && notices.length === 0 && !modelMessage;
  const StatusIcon = isQuiet ? CheckCircle2 : AlertTriangle;
  const statusLabel = provenance.overall_freshness === "fresh" && notices.length === 0
    ? "Inputs verified"
    : provenance.overall_freshness === "expired"
      ? "Inputs expired"
      : "Input attention required";

  return (
    <section className={`provenance-badge is-${provenance.overall_freshness} ${isQuiet ? "is-quiet" : "is-attention"}`} aria-label="Prediction data provenance">
      <div className="provenance-badge-top">
        <span className="provenance-badge-status"><StatusIcon size={15} aria-hidden="true" /> {statusLabel}</span>
        <span className="provenance-badge-overall">Overall: {provenance.overall_freshness}</span>
      </div>
      <div className="provenance-source-grid">
        {INPUTS.map(([key, label]) => {
          const input = provenance[key];
          return (
            <div className="provenance-source" key={key} title={input.detail ?? `Retrieved ${input.retrieved_at}`}>
              <span>{label}</span>
              <strong>{provenanceSourceName(input.source)}</strong>
              <small>{ageLabel(input)} · {input.freshness}</small>
            </div>
          );
        })}
      </div>
      {!isQuiet && notices.length > 0 && <div className="provenance-notices" role="status">{notices.map((notice) => <p key={notice}><Info size={14} aria-hidden="true" /> {notice}</p>)}</div>}
      {modelMessage && <p className="provenance-model-notice"><AlertTriangle size={14} aria-hidden="true" /> {modelMessage}</p>}
      <div className="provenance-citations" aria-label="Catalog citations">
        <span><Info size={12} aria-hidden="true" /> RF sources</span>
        {citation("Station", provenance.catalog.source.station)}
        {citation("Satellite", provenance.catalog.source.satellite)}
      </div>
    </section>
  );
}
