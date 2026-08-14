import { z } from "zod";

const finiteNumber = z.number().finite();

export const LinkBudgetConfigSchema = z.object({
  lat: finiteNumber.min(-90).max(90),
  lon: finiteNumber.min(-180).max(180),
  elevation_m: finiteNumber.min(0),
  freq_ghz: finiteNumber.positive(),
  eirp_dbw: finiteNumber,
  g_t_dbk: finiteNumber,
  satellite_name: z.string().trim().min(1),
});

export const SatelliteListResponseSchema = z.object({
  satellites: z.array(z.string()),
});

export const LiveOrbitPositionSchema = z.object({
  lat: finiteNumber,
  lng: finiteNumber,
  alt: finiteNumber,
  slant_range_km: finiteNumber,
  elevation_deg: finiteNumber,
  snr_db: finiteNumber,
  rain_atten: finiteNumber,
});

export const OrbitTrajectoryPointSchema = z.object({
  lat: finiteNumber,
  lng: finiteNumber,
  alt: finiteNumber,
});

export const LiveOrbitResponseSchema = z.object({
  satellite: z.string().trim().min(1),
  current_position: LiveOrbitPositionSchema,
  trajectory: z.array(OrbitTrajectoryPointSchema),
});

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
  rank_score: finiteNumber,
  is_best_predicted: z.boolean(),
});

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
});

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
  shap_receipt: ShapReceiptSchema,
});

export const HistoricalPassRecordSchema = z.object({
  pass_id: z.number().int().positive(),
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
});

export const SimulateTestPassResponseSchema = z.object({
  pass_id: z.number().int().positive(),
  is_test_set: z.boolean(),
  records: z.array(HistoricalPassRecordSchema).min(1),
});

export const ErrorResponseSchema = z.object({ error: z.string().min(1) });

export type LinkBudgetConfigInput = z.infer<typeof LinkBudgetConfigSchema>;
