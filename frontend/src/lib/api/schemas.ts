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
}).passthrough();

export const LiveOrbitPositionSchema = z.object({
  lat: finiteNumber,
  lng: finiteNumber,
  alt: finiteNumber,
  slant_range_km: finiteNumber,
  elevation_deg: finiteNumber,
  snr_db: finiteNumber,
  rain_atten: finiteNumber.optional(),
  cn0_dbhz: finiteNumber.optional(),
  is_visible: z.boolean().optional(),
  tle_age_hours: finiteNumber.optional(),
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
  shap_receipt: ShapReceiptSchema,
  capacity_estimate: z.object({ p10_mb: finiteNumber, p50_mb: finiteNumber, p90_mb: finiteNumber, outage_probability: finiteNumber.optional() }).optional(),
  snr_source: z.string().optional(),
  forecast_model_version: z.string().optional(),
  plan_ref: z.string().nullable().optional(),
  data_provenance: z.record(z.string(), z.unknown()).optional(),
  physics_receipt: z.record(z.string(), z.unknown()).optional(),
}).passthrough();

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

export const SnrReadingSchema = z.object({
  satellite: z.string(),
  norad_id: z.number().int(),
  station_id: z.string().optional(),
  frequency_mhz: finiteNumber,
  timestamp: z.string(),
  signal_db: finiteNumber.nullable().optional(),
  noise_floor_db: finiteNumber.nullable().optional(),
  snr_db: finiteNumber,
  physics_snr_db: finiteNumber.nullable().optional(),
  source: z.string(),
  type: z.enum(["measured", "estimated"]),
  observation_id: z.union([z.number(), z.string()]).optional(),
  quality: z.string().optional(),
  elevation_deg: finiteNumber.optional(),
  azimuth_deg: finiteNumber.optional(),
}).passthrough();

export const SnrHistoryResponseSchema = z.object({ satellite: z.string(), norad_id: z.number().int(), days: z.number().int(), observations: z.array(SnrReadingSchema) }).passthrough();

export const ProductSchema = z.object({
  id: z.string(), name: z.string(), satellite_norad: z.number().int(), size_bytes: z.number().int(), created_at: z.string(), deadline: z.string(),
  priority: z.enum(["critical", "high", "routine", "bulk"]), required_confidence: finiteNumber, splittable: z.boolean(), progressive: z.boolean(), min_useful_fraction: finiteNumber,
  eligible_stations: z.array(z.string()).nullable(), state: z.enum(["waiting", "scheduled", "in_transit", "partial", "delivered", "expired"]), delivered_bytes: z.number().int(),
}).passthrough();
export const ProductsResponseSchema = z.array(ProductSchema);
export const ContactForecastSchema = z.object({ contact_id: z.string(), p10_bytes: z.number().int(), p50_bytes: z.number().int(), p90_bytes: z.number().int(), outage_probability: finiteNumber, model_version: z.string(), issued_at: z.string(), snr_source: z.string().optional(), drivers: z.array(z.record(z.string(), z.unknown())).optional() }).passthrough();
export const ContactSchema = z.object({ id: z.string(), satellite_norad: z.number().int(), station_id: z.string(), aos: z.string(), los: z.string(), max_elevation_deg: finiteNumber, profile: z.array(z.record(z.string(), z.unknown())).optional(), nominal_capacity_bytes: z.number().int(), forecast: ContactForecastSchema.nullable().optional() }).passthrough();
export const PlanAllocationSchema = z.object({ plan_id: z.string(), product_id: z.string(), contact_id: z.string(), committed_bytes: z.number().int(), flex_bytes: z.number().int(), total_bytes: z.number().int(), role: z.enum(["primary", "backup"]), order_index: z.number().int() }).passthrough();
export const ExplanationFactSchema = z.object({ fact_id: z.string(), type: z.string(), text: z.string().optional(), rendered: z.string().optional(), data: z.record(z.string(), z.unknown()).optional(), values: z.record(z.string(), z.unknown()).optional(), contact_id: z.string().optional(), product_id: z.string().optional(), feature: z.string().optional(), contribution: finiteNumber.optional() }).passthrough();
export const CommitmentContactSchema = z.object({ contact_id: z.string(), station_id: z.string(), station: z.string(), aos: z.string(), los: z.string(), role: z.enum(["primary", "backup"]), committed_bytes: z.number().int(), flex_bytes: z.number().int() }).passthrough();
export const PlanTimelineContactSchema = z.object({ contact_id: z.string(), station_id: z.string(), satellite_norad: z.number().int(), aos: z.string(), los: z.string(), capacity: z.object({ p10_mb: finiteNumber, p50_mb: finiteNumber, p90_mb: finiteNumber }), outage_probability: finiteNumber, playlist: z.array(z.object({ product_id: z.string(), product_name: z.string(), committed_mb: finiteNumber, flex_mb: finiteNumber, role: z.enum(["primary", "backup"]), order_index: z.number().int(), drops_below_capacity_fraction: finiteNumber.nullable() }).passthrough()), cut_lines: z.object({ committed_mb: finiteNumber, flex_mb: finiteNumber }).optional() }).passthrough();
export const PlanTimelineSchema = z.object({ plan_id: z.string(), horizon_start: z.string().optional(), horizon_end: z.string().optional(), contacts: z.array(PlanTimelineContactSchema), timeline: z.array(z.record(z.string(), z.unknown())).optional() }).passthrough();
export const CommitmentSchema = z.object({ id: z.string(), product_id: z.string(), plan_id: z.string(), promised_by: z.string(), promised_confidence: finiteNumber, current_confidence: finiteNumber, contact_chain: z.array(CommitmentContactSchema), status: z.enum(["open", "met", "missed", "revised", "released"]), prev_hash: z.string().optional(), hash: z.string().optional() }).passthrough();
export const CommitmentsResponseSchema = z.array(CommitmentSchema);
export const PlanSchema = z.object({ id: z.string(), plan_id: z.string(), created_at: z.string(), horizon_start: z.string(), horizon_end: z.string(), objective_value: finiteNumber, solver_status: z.string(), allocations: z.array(PlanAllocationSchema), confidence: z.record(z.string(), finiteNumber), certificate: z.record(z.string(), z.unknown()).optional(), explanations: z.array(ExplanationFactSchema).optional(), commitments: z.array(CommitmentSchema).optional() }).passthrough();
export const ExplanationResponseSchema = z.object({ plan_id: z.string().optional(), facts: z.array(ExplanationFactSchema), text: z.string().optional(), narrative: z.string().nullable().optional(), source: z.string().optional() }).passthrough();
export const CalibrationReportSchema = z.object({ reliability_diagram: z.array(z.object({ bin: z.number().int(), predicted_confidence: finiteNumber, observed_hit_rate: finiteNumber, count: z.number().int() })), brier_score: finiteNumber.nullable(), closed_commitments: z.number().int() }).passthrough();
export const ReplayResultSchema = z.object({ contact_id: z.string(), plan_id: z.string(), actual_bytes: z.number().int(), predicted_p50: z.number().int(), remaining_capacity: z.number().int(), delivered_by_product: z.record(z.string(), z.number().int()), updated_products: z.array(ProductSchema), commitment_events: z.array(z.record(z.string(), z.unknown())), replan_requested: z.boolean() }).passthrough();

export const ErrorResponseSchema = z.object({ error: z.union([z.string().min(1), z.record(z.string(), z.unknown())]) }).passthrough();

export type LinkBudgetConfigInput = z.infer<typeof LinkBudgetConfigSchema>;
