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
};

export type LiveOrbitPosition = {
  lat: number;
  lng: number;
  alt: number;
  slant_range_km: number;
  elevation_deg: number;
  snr_db: number;
  rain_atten: number;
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
