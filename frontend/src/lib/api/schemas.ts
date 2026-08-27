import { z } from "zod";

const finiteNumber = z.number().finite();

export const LinkBudgetConfigSchema = z.object({
  lat: finiteNumber.min(-90).max(90),
  lon: finiteNumber.min(-180).max(180),
  elevation_m: finiteNumber.min(0).max(10_000),
  freq_ghz: finiteNumber.gt(0.01).max(100),
  eirp_dbw: finiteNumber.min(-100).max(100),
  g_t_dbk: finiteNumber.min(-100).max(100),
  station_id: z.string().trim().min(1).max(64),
  satellite_name: z.string().trim().min(1).max(160),
});

export const StationCatalogEntrySchema = z.object({
  id: z.string().min(1),
  name: z.string().min(1),
  lat: finiteNumber.min(-90).max(90),
  lon: finiteNumber.min(-180).max(180),
  elevation_m: finiteNumber.min(0),
  min_elevation_deg: finiteNumber.min(0).max(90),
  g_t_dbk: finiteNumber.min(-100).max(100),
  polarization_loss_db: finiteNumber.min(0).max(100),
  source: z.string().url(),
  accuracy_note: z.string().nullable().optional(),
  bandwidth_assumption: z.string().nullable().optional(),
}).passthrough();

export const SatelliteCatalogEntrySchema = z.object({
  name: z.string().min(1),
  norad_id: z.number().int().positive(),
  station_id: z.string().min(1),
  freq_ghz: finiteNumber.gt(0),
  eirp_dbw: finiteNumber,
  bandwidth_hz: finiteNumber.gt(0),
  bandwidth_assumption: z.string().nullable().optional(),
  modulation: z.string().nullable().optional(),
  coding: z.string().nullable().optional(),
  analog_voice: z.boolean(),
  eirp_experimental_dbw: finiteNumber.nullable().optional(),
  source: z.string().url(),
}).passthrough();

export const MissionConfigResponseSchema = z.object({
  stations: z.array(StationCatalogEntrySchema).min(1),
  satellites: z.array(SatelliteCatalogEntrySchema).min(1),
  catalog_path: z.string().optional(),
  source: z.string().optional(),
}).passthrough();

export const ErrorResponseSchema = z.object({
  error: z.union([z.string().min(1), z.record(z.string(), z.unknown())]),
  code: z.string().min(1).optional(),
  detail: z.unknown().optional(),
}).passthrough();

export const SatelliteListResponseSchema = z.object({
  satellites: z.array(z.string().min(1)),
  degraded: z.boolean().optional(),
  source: z.string().optional(),
}).passthrough();

export const SourceProvenanceSchema = z.object({
  source: z.string().min(1),
  retrieved_at: z.string().min(1),
  valid_until: z.string().min(1).nullable(),
  age_seconds: finiteNumber.nonnegative().nullable(),
  freshness: z.enum(["fresh", "stale", "expired"]),
  degraded: z.boolean(),
  detail: z.string().nullable(),
}).passthrough();

export const CatalogProvenanceSchema = z.object({
  station_id: z.string().min(1),
  satellite: z.string().min(1),
  satellite_norad: z.number().int().positive(),
  rf_source: z.literal("catalog"),
  retrieved_at: z.string().min(1),
  source: z.object({
    station: z.string().min(1),
    satellite: z.string().min(1),
  }),
  station_source: z.string().min(1),
  satellite_source: z.string().min(1),
  catalog_path: z.string(),
  pairing: z.string().min(1),
  bandwidth_assumption: z.string().nullable(),
}).passthrough();

export const ModelProvenanceSchema = z.object({
  version: z.string().min(1),
  source: z.string().min(1),
  retrieved_at: z.string().min(1),
  ranker_status: z.string().min(1).optional(),
}).passthrough();

export const PredictionProvenanceSchema = z.object({
  tle: SourceProvenanceSchema,
  weather: SourceProvenanceSchema,
  space_weather: SourceProvenanceSchema,
  catalog: CatalogProvenanceSchema,
  model: ModelProvenanceSchema,
  overall_freshness: z.enum(["fresh", "stale", "expired"]),
}).passthrough();

export const LiveOrbitPositionSchema = z.object({
  lat: finiteNumber,
  lng: finiteNumber,
  alt: finiteNumber,
  slant_range_km: finiteNumber,
  elevation_deg: finiteNumber,
  snr_db: finiteNumber,
  rain_atten: finiteNumber.optional(),
  gas_atten: finiteNumber.optional(),
  ionospheric_loss_db: finiteNumber.optional(),
  atmospheric_loss_db: finiteNumber.optional(),
  cn0_dbhz: finiteNumber.optional(),
  is_visible: z.boolean().optional(),
  tle_age_hours: finiteNumber.optional(),
  azimuth_deg: finiteNumber.optional(),
}).passthrough();

export const OrbitTrajectoryPointSchema = z.object({
  lat: finiteNumber,
  lng: finiteNumber,
  alt: finiteNumber,
});

export const LiveOrbitResponseSchema = z.object({
  satellite: z.string().trim().min(1),
  current_position: LiveOrbitPositionSchema,
  trajectory: z.array(OrbitTrajectoryPointSchema),
  provenance: PredictionProvenanceSchema,
}).passthrough();

export const LiveOrbitStreamEnvelopeSchema = z.object({
  sequence: z.number().int().nonnegative(),
  server_timestamp: z.string().min(1),
  data: LiveOrbitResponseSchema,
});

export const LiveOrbitStreamErrorSchema = z.object({
  message: z.string().min(1),
  server_timestamp: z.string().min(1).optional(),
});

export const WindowResultSchema = z.object({
  start_minute_offset: z.number().int().nonnegative(),
  start_timestamp: z.string(),
  duration_mins: z.number().int().positive(),
  window_score: finiteNumber,
});

export const WindowErrorSchema = z.object({ error: z.string().min(1) });
export const PayloadWindowSchema = z.union([WindowResultSchema, WindowErrorSchema]);

export const PassMinuteSchema = z.object({
  timestamp: z.string(),
  minute_offset: z.number().int().nonnegative(),
  slant_range_km: finiteNumber,
  elevation_deg: finiteNumber,
  rain_rate_mmh: finiteNumber,
  humidity: finiteNumber,
  cloud_cover: finiteNumber,
  f107_flux: finiteNumber,
  k_index: finiteNumber,
  snr_db: finiteNumber,
  sat_lat: finiteNumber,
  sat_lon: finiteNumber,
  rain_rate_delta: finiteNumber.optional(),
  elevation_vs_range: finiteNumber.optional(),
  gas_attenuation_db: finiteNumber.optional(),
  ionospheric_loss_db: finiteNumber.optional(),
  rank_score: finiteNumber,
  is_best_predicted: z.boolean(),
}).passthrough();

export const BestTimeInstanceSchema = z.object({
  minute_offset: z.number().int().nonnegative(),
  timestamp: z.string(),
  rank_score: finiteNumber,
});

export const ShapContributionSchema = z.object({
  name: z.string(),
  actual_value: finiteNumber,
  contribution: finiteNumber,
});

export const ShapReceiptSchema = z.object({
  base_value: finiteNumber,
  additive_contributions: z.array(ShapContributionSchema),
  llm_explanation: z.string().optional(),
  llm_status: z.enum(["received", "failed", "skipped"]).optional(),
  llm_provider: z.string().optional(),
  llm_error: z.string().optional(),
}).passthrough();

export const SimulatePassResponseSchema = z.object({
  pass_id: z.string(),
  latency_ms: finiteNumber,
  best_time_instance: BestTimeInstanceSchema,
  payload_windows: z.object({
    telemetry_1min: PayloadWindowSchema,
    imagery_3min: PayloadWindowSchema,
    sar_5min: PayloadWindowSchema,
  }),
  pass_data: z.array(PassMinuteSchema).min(1),
  shap_receipt: ShapReceiptSchema.optional(),
  capacity_estimate: z.object({
    p10_mb: finiteNumber,
    p50_mb: finiteNumber,
    p90_mb: finiteNumber,
    outage_probability: finiteNumber.optional(),
  }).optional(),
  snr_source: z.string().optional(),
  model_version: z.string().optional(),
  ranker_status: z.string().optional(),
  bandwidth_assumption: z.string().nullable().optional(),
  data_provenance: z.record(z.string(), z.unknown()).optional(),
  physics_receipt: z.record(z.string(), z.unknown()).optional(),
  provenance: PredictionProvenanceSchema,
}).passthrough();

export const TleRefreshResponseSchema = z.object({
  refreshed_at: z.string().min(1),
  outcomes: z.record(z.string(), z.unknown()),
  degraded: z.boolean(),
  source: z.string().min(1),
}).passthrough();

export const HistoricalPassRecordSchema = z.object({
  pass_id: z.string().min(1),
  timestamp: z.string().min(1),
  slant_range_km: finiteNumber,
  elevation_deg: finiteNumber,
  rain_rate_mmh: finiteNumber,
  humidity: finiteNumber,
  cloud_cover: finiteNumber,
  f107_flux: finiteNumber,
  k_index: finiteNumber,
  fspl_db: finiteNumber,
  l_atm_db: finiteNumber,
  snr_db: finiteNumber,
  predicted_rank: finiteNumber,
  is_best_actual: z.boolean(),
  is_best_predicted: z.boolean(),
}).passthrough();

export const SimulateTestPassResponseSchema = z.object({
  pass_id: z.string().min(1),
  is_test_set: z.boolean(),
  records: z.array(HistoricalPassRecordSchema).min(1),
});

export const ModelInfoSchema = z.object({
  model_version: z.string(),
  status: z.string(),
  artifact_path: z.string().nullable().optional(),
  features: z.array(z.object({
    name: z.string(),
    display_name: z.string().optional(),
    unit: z.string().optional(),
  })),
  metrics: z.object({
    passes: finiteNumber.optional(),
    ndcg: finiteNumber.nullable().optional(),
    kendall_tau: finiteNumber.nullable().optional(),
    elevation_baseline_ndcg: finiteNumber.nullable().optional(),
    ndcg_minus_elevation_baseline: finiteNumber.nullable().optional(),
    train_passes: finiteNumber.optional(),
    test_passes: finiteNumber.optional(),
  }).passthrough(),
  split: z.record(z.string(), z.unknown()),
  message: z.string().optional(),
}).passthrough();

export type LinkBudgetConfigInput = z.infer<typeof LinkBudgetConfigSchema>;
