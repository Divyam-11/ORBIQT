"use client";

import { useEffect, useState, type FormEvent } from "react";

import SpecularButton from "@/components/SpecularButton";
import SatelliteSelector from "@/components/mission/SatelliteSelector";
import type { LinkBudgetConfig } from "@/lib/api/types";
import { validateMissionConfig } from "@/lib/mission/config";
import { useMissionConfig } from "@/lib/mission/MissionConfigProvider";

type Draft = Record<keyof LinkBudgetConfig, string>;

type MissionConfigFormProps = {
  initialConfig: LinkBudgetConfig;
  onSubmit: (config: LinkBudgetConfig) => void;
  onCancel?: () => void;
  submitLabel?: string;
  compact?: boolean;
  autoFocus?: boolean;
};

function toDraft(config: LinkBudgetConfig): Draft {
  return {
    lat: String(config.lat),
    lon: String(config.lon),
    elevation_m: String(config.elevation_m),
    freq_ghz: String(config.freq_ghz),
    eirp_dbw: String(config.eirp_dbw),
    g_t_dbk: String(config.g_t_dbk),
    station_id: config.station_id,
    satellite_name: config.satellite_name,
  };
}

function toConfig(draft: Draft): LinkBudgetConfig {
  return {
    lat: Number(draft.lat),
    lon: Number(draft.lon),
    elevation_m: Number(draft.elevation_m),
    freq_ghz: Number(draft.freq_ghz),
    eirp_dbw: Number(draft.eirp_dbw),
    g_t_dbk: Number(draft.g_t_dbk),
    station_id: draft.station_id,
    satellite_name: draft.satellite_name,
  };
}

export default function MissionConfigForm({ initialConfig, onSubmit, onCancel, submitLabel = "Apply configuration", compact = false, autoFocus = false }: MissionConfigFormProps) {
  const { configForSatellite } = useMissionConfig();
  const [draft, setDraft] = useState<Draft>(() => toDraft(initialConfig));
  const [error, setError] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDraft(toDraft(initialConfig));
      setError("");
    }, 0);
    return () => window.clearTimeout(timer);
  }, [initialConfig]);

  const setField = (field: keyof Draft, value: string) => {
    setDraft((current) => ({ ...current, [field]: value }));
    setError("");
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const nextConfig = toConfig(draft);
    const result = validateMissionConfig(nextConfig);
    if (!result.success) {
      setError("Check the highlighted values. Latitude and longitude must stay within valid geographic bounds, and frequency must be greater than zero.");
      return;
    }
    onSubmit(result.data);
  };

  const field = (name: keyof Draft, label: string, unit: string, min?: number, step = "any") => (
    <label className="config-field simulator-config-field" key={name}>
      <span>{label}</span>
      <div className="config-input-wrap">
        <input
          autoFocus={autoFocus && name === "lat"}
          type="number"
          value={draft[name]}
          min={min}
          step={step}
          onChange={(event) => setField(name, event.target.value)}
          aria-label={label}
          aria-invalid={Boolean(error)}
        />
        <small>{unit}</small>
      </div>
    </label>
  );

  return (
    <form className={`simulator-config-form ${compact ? "is-compact" : ""}`} onSubmit={submit}>
      <SatelliteSelector value={draft.satellite_name} onChange={(value) => setDraft(toDraft(configForSatellite(value)))} />
      <div className="config-grid simulator-config-grid">
        {/* Catalog values can carry more precision than a fixed browser step.
            The schema remains the source of truth for numeric bounds. */}
        {field("lat", "Latitude", "°", -90)}
        {field("lon", "Longitude", "°", -180)}
        {field("elevation_m", "Station altitude", "m", 0)}
        {field("freq_ghz", "Downlink frequency", "GHz", 0)}
        {field("eirp_dbw", "Satellite EIRP", "dBW")}
        {field("g_t_dbk", "Ground station G/T", "dB/K")}
      </div>
      {error && <p className="form-error simulator-form-error" role="alert">{error}</p>}
      <div className="simulator-config-actions">
        {onCancel && <button className="text-button" type="button" onClick={onCancel}>Cancel</button>}
        <SpecularButton type="submit" size="sm" className="hero-specular simulator-config-submit">{submitLabel}</SpecularButton>
      </div>
    </form>
  );
}
