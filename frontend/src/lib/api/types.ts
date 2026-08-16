export type LinkBudgetConfig = {
  lat: number;
  lon: number;
  elevation_m: number;
  freq_ghz: number;
  eirp_dbw: number;
  g_t_dbk: number;
  satellite_name: string;
};

export type SatelliteListResponse = {
  satellites: string[];
  degraded?: boolean;
  source?: string;
};

export type LiveOrbitPosition = {
  lat: number;
  lng: number;
  alt: number;
  slant_range_km: number;
  elevation_deg: number;
  snr_db: number;
  rain_atten?: number;
  cn0_dbhz?: number;
  is_visible?: boolean;
  tle_age_hours?: number;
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

export type WindowError = {
  error: string;
};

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
  snr_db: number;
  sat_lat: number;
  sat_lon: number;
  rain_rate_delta?: number;
  elevation_vs_range?: number;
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
  shap_receipt: ShapReceipt;
  capacity_estimate?: { p10_mb: number; p50_mb: number; p90_mb: number; outage_probability?: number };
  snr_source?: "measured_calibrated" | "physics_only" | "d1_quantile_model" | string;
  forecast_model_version?: string;
  plan_ref?: string | null;
  data_provenance?: Record<string, unknown>;
  physics_receipt?: Record<string, unknown>;
};

export type SnrReading = {
  satellite: string;
  norad_id: number;
  station_id?: string;
  frequency_mhz: number;
  timestamp: string;
  signal_db?: number | null;
  noise_floor_db?: number | null;
  snr_db: number;
  physics_snr_db?: number | null;
  source: string;
  type: "measured" | "estimated";
  observation_id?: number | string;
  quality?: string;
  elevation_deg?: number;
  azimuth_deg?: number;
};

export type SnrHistoryResponse = {
  satellite: string;
  norad_id: number;
  days: number;
  observations: SnrReading[];
};

export type ProductState = "waiting" | "scheduled" | "in_transit" | "partial" | "delivered" | "expired";
export type ProductPriority = "critical" | "high" | "routine" | "bulk";

export type Product = {
  id: string;
  name: string;
  satellite_norad: number;
  size_bytes: number;
  created_at: string;
  deadline: string;
  priority: ProductPriority;
  required_confidence: number;
  splittable: boolean;
  progressive: boolean;
  min_useful_fraction: number;
  eligible_stations: string[] | null;
  state: ProductState;
  delivered_bytes: number;
};

export type ProductInput = {
  id?: string;
  name: string;
  satellite_norad: number;
  size_bytes: number;
  deadline: string;
  created_at?: string;
  priority?: ProductPriority;
  required_confidence?: number;
  splittable?: boolean;
  progressive?: boolean;
  min_useful_fraction?: number;
  eligible_stations?: string[] | null;
};

export type ContactForecast = {
  contact_id: string;
  p10_bytes: number;
  p50_bytes: number;
  p90_bytes: number;
  outage_probability: number;
  model_version: string;
  issued_at: string;
  snr_source?: string;
  drivers?: Array<Record<string, unknown>>;
};

export type Contact = {
  id: string;
  satellite_norad: number;
  station_id: string;
  aos: string;
  los: string;
  max_elevation_deg: number;
  profile?: Array<Record<string, unknown>>;
  nominal_capacity_bytes: number;
  forecast?: ContactForecast | null;
};

export type PlanAllocation = {
  plan_id: string;
  product_id: string;
  contact_id: string;
  committed_bytes: number;
  flex_bytes: number;
  total_bytes: number;
  role: "primary" | "backup";
  order_index: number;
};

export type Plan = {
  id: string;
  plan_id: string;
  created_at: string;
  horizon_start: string;
  horizon_end: string;
  objective_value: number;
  solver_status: string;
  allocations: PlanAllocation[];
  confidence: Record<string, number>;
  certificate?: Record<string, unknown>;
  explanations?: ExplanationFact[];
  commitments?: Commitment[];
};

export type PlanTimelineContact = {
  contact_id: string;
  station_id: string;
  satellite_norad: number;
  aos: string;
  los: string;
  capacity: { p10_mb: number; p50_mb: number; p90_mb: number };
  outage_probability: number;
  playlist: Array<{
    product_id: string;
    product_name: string;
    committed_mb: number;
    flex_mb: number;
    role: "primary" | "backup";
    order_index: number;
    drops_below_capacity_fraction: number | null;
  }>;
  cut_lines?: { committed_mb: number; flex_mb: number };
};

export type PlanTimeline = {
  plan_id: string;
  horizon_start?: string;
  horizon_end?: string;
  contacts: PlanTimelineContact[];
  timeline?: Array<Record<string, unknown>>;
};

export type Commitment = {
  id: string;
  product_id: string;
  plan_id: string;
  promised_by: string;
  promised_confidence: number;
  current_confidence: number;
  contact_chain: Array<{
    contact_id: string;
    station_id: string;
    station: string;
    aos: string;
    los: string;
    role: "primary" | "backup";
    committed_bytes: number;
    flex_bytes: number;
  }>;
  status: "open" | "met" | "missed" | "revised" | "released";
  prev_hash?: string;
  hash?: string;
};

export type ExplanationFact = {
  fact_id: string;
  type: string;
  text?: string;
  rendered?: string;
  data?: Record<string, unknown>;
  values?: Record<string, unknown>;
  contact_id?: string;
  product_id?: string;
  feature?: string;
  contribution?: number;
};

export type ExplanationResponse = {
  plan_id?: string;
  facts: ExplanationFact[];
  text?: string;
  narrative?: string | null;
  source?: string;
};

export type CalibrationReport = {
  reliability_diagram: Array<{ bin: number; predicted_confidence: number; observed_hit_rate: number; count: number }>;
  brier_score: number | null;
  closed_commitments: number;
  station_reliability?: Array<Record<string, unknown>>;
  forecast_mae?: Array<Record<string, unknown>>;
};

export type ReplayResult = {
  contact_id: string;
  plan_id: string;
  actual_bytes: number;
  predicted_p50: number;
  remaining_capacity: number;
  delivered_by_product: Record<string, number>;
  updated_products: Product[];
  commitment_events: Array<Record<string, unknown>>;
  replan_requested: boolean;
};

export type HistoricalPassRecord = {
  pass_id: number;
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
};

export type SimulateTestPassResponse = {
  pass_id: number;
  is_test_set: boolean;
  records: HistoricalPassRecord[];
};

export type ApiErrorKind = "network" | "backend" | "http" | "invalid";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status?: number;

  constructor(message: string, kind: ApiErrorKind, status?: number) {
    super(message);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
  }
}

export function isWindowAvailable(window: PayloadWindow): window is WindowResult {
  return "start_minute_offset" in window;
}
