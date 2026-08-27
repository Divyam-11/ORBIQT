export type LinkBudgetConfig = {
  lat: number;
  lon: number;
  elevation_m: number;
  freq_ghz: number;
  eirp_dbw: number;
  g_t_dbk: number;
  station_id: string;
  satellite_name: string;
};

export type StationCatalogEntry = {
  id: string;
  name: string;
  lat: number;
  lon: number;
  elevation_m: number;
  min_elevation_deg: number;
  g_t_dbk: number;
  polarization_loss_db: number;
  source: string;
  accuracy_note?: string | null;
  bandwidth_assumption?: string | null;
};

export type SatelliteCatalogEntry = {
  name: string;
  norad_id: number;
  station_id: string;
  freq_ghz: number;
  eirp_dbw: number;
  bandwidth_hz: number;
  bandwidth_assumption?: string | null;
  modulation?: string | null;
  coding?: string | null;
  analog_voice: boolean;
  eirp_experimental_dbw?: number | null;
  source: string;
};

export type MissionConfigResponse = {
  stations: StationCatalogEntry[];
  satellites: SatelliteCatalogEntry[];
  catalog_path?: string;
  source?: string;
};

export type SatelliteListResponse = {
  satellites: string[];
  degraded?: boolean;
  source?: string;
};

export type TleRefreshResponse = {
  refreshed_at: string;
  outcomes: Record<string, unknown>;
  degraded: boolean;
  source: string;
};

export type Freshness = "fresh" | "stale" | "expired";

export type SourceProvenance = {
  source: string;
  retrieved_at: string;
  valid_until: string | null;
  age_seconds: number | null;
  freshness: Freshness;
  degraded: boolean;
  detail: string | null;
};

export type CatalogProvenance = {
  station_id: string;
  satellite: string;
  satellite_norad: number;
  rf_source: "catalog";
  retrieved_at: string;
  source: {
    station: string;
    satellite: string;
  };
  station_source: string;
  satellite_source: string;
  catalog_path: string;
  pairing: string;
  bandwidth_assumption: string | null;
};

export type ModelProvenance = {
  version: string;
  source: string;
  retrieved_at: string;
  ranker_status?: string;
};

export type PredictionProvenance = {
  tle: SourceProvenance;
  weather: SourceProvenance;
  space_weather: SourceProvenance;
  catalog: CatalogProvenance;
  model: ModelProvenance;
  overall_freshness: Freshness;
};

export type LiveOrbitPosition = {
  lat: number;
  lng: number;
  alt: number;
  slant_range_km: number;
  elevation_deg: number;
  snr_db: number;
  rain_atten?: number;
  gas_atten?: number;
  ionospheric_loss_db?: number;
  atmospheric_loss_db?: number;
  cn0_dbhz?: number;
  is_visible?: boolean;
  tle_age_hours?: number;
  azimuth_deg?: number;
};

export type OrbitTrajectoryPoint = {
  lat: number;
  lng: number;
  alt: number;
};

export type LiveOrbitResponse = {
  satellite: string;
  current_position: LiveOrbitPosition;
  trajectory: OrbitTrajectoryPoint[];
  provenance: PredictionProvenance;
};

export type LiveOrbitStreamEnvelope = {
  sequence: number;
  server_timestamp: string;
  data: LiveOrbitResponse;
};

export type WindowResult = {
  start_minute_offset: number;
  start_timestamp: string;
  duration_mins: number;
  window_score: number;
};

export type WindowError = { error: string };
export type PayloadWindow = WindowResult | WindowError;

export type PassMinute = {
  timestamp: string;
  minute_offset: number;
  slant_range_km: number;
  elevation_deg: number;
  rain_rate_mmh: number;
  humidity: number;
  cloud_cover: number;
  f107_flux: number;
  k_index: number;
  weather_source?: string;
  space_weather_source?: string;
  snr_db: number;
  sat_lat: number;
  sat_lon: number;
  rain_rate_delta?: number;
  elevation_vs_range?: number;
  gas_attenuation_db?: number;
  ionospheric_loss_db?: number;
  rank_score: number;
  is_best_predicted: boolean;
};

export type BestTimeInstance = {
  minute_offset: number;
  timestamp: string;
  rank_score: number;
};

export type ShapContribution = {
  name: string;
  actual_value: number;
  contribution: number;
};

export type ShapReceipt = {
  base_value: number;
  additive_contributions: ShapContribution[];
  llm_explanation?: string;
  llm_status?: "received" | "failed" | "skipped";
  llm_provider?: string;
  llm_error?: string;
};

export type SimulatePassResponse = {
  pass_id: string;
  latency_ms: number;
  best_time_instance: BestTimeInstance;
  payload_windows: {
    telemetry_1min: PayloadWindow;
    imagery_3min: PayloadWindow;
    sar_5min: PayloadWindow;
  };
  pass_data: PassMinute[];
  shap_receipt?: ShapReceipt;
  capacity_estimate?: { p10_mb: number; p50_mb: number; p90_mb: number; outage_probability?: number };
  snr_source?: string;
  model_version?: string;
  ranker_status?: string;
  bandwidth_assumption?: string | null;
  data_provenance?: Record<string, unknown>;
  physics_receipt?: Record<string, unknown>;
  provenance: PredictionProvenance;
};

export type HistoricalPassRecord = {
  pass_id: string;
  timestamp: string;
  slant_range_km: number;
  elevation_deg: number;
  rain_rate_mmh: number;
  humidity: number;
  cloud_cover: number;
  f107_flux: number;
  k_index: number;
  fspl_db: number;
  l_atm_db: number;
  snr_db: number;
  predicted_rank: number;
  is_best_actual: boolean;
  is_best_predicted: boolean;
  [key: string]: unknown;
};

export type SimulateTestPassResponse = {
  pass_id: string;
  is_test_set: boolean;
  records: HistoricalPassRecord[];
};

export type ModelFeature = {
  name: string;
  display_name?: string;
  unit?: string;
};

export type ModelInfo = {
  model_version: string;
  status: "loaded" | "fallback" | string;
  artifact_path?: string | null;
  features: ModelFeature[];
  metrics: {
    passes?: number;
    ndcg?: number | null;
    kendall_tau?: number | null;
    elevation_baseline_ndcg?: number | null;
    ndcg_minus_elevation_baseline?: number | null;
    train_passes?: number;
    test_passes?: number;
  };
  split: Record<string, unknown>;
  metadata?: Record<string, unknown>;
  message?: string;
};

export type ApiErrorKind = "network" | "backend" | "http" | "invalid";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status?: number;
  readonly code?: string;
  readonly detail?: unknown;

  constructor(message: string, kind: ApiErrorKind, status?: number, code?: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

export function isWindowAvailable(window: PayloadWindow): window is WindowResult {
  return "start_minute_offset" in window;
}
