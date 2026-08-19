import { z } from "zod";

const finiteNumber = z.number().finite();

export const GateReadingSchema = z.object({
  semantic: finiteNumber,
  channel: finiteNumber,
  coordination: finiteNumber,
  product: finiteNumber,
});

export const FrameSatelliteSchema = z.object({
  norad_id: z.number().int(),
  name: z.string(),
  role: z.string(),
  instrument: z.string(),
  lat: finiteNumber,
  lon: finiteNumber,
  altitude_km: finiteNumber,
  elevation_deg: finiteNumber,
  visible: z.boolean(),
  eclipse: z.boolean(),
  battery_wh: finiteNumber,
  alive: z.boolean(),
  tile_class: z.string(),
  tile_voi: finiteNumber,
  is_priority: z.boolean(),
  gates: GateReadingSchema,
  is_leader: z.boolean(),
  sense: z.boolean(),
  transmit_intent: z.boolean(),
  transmitting: z.boolean(),
  delivered_voi: finiteNumber,
  /** Running totals for this satellite, carried on every frame. */
  cumulative: z
    .object({
      transmissions: z.number().int(),
      sense_count: z.number().int(),
      total_voi: finiteNumber,
      voi_per_joule: finiteNumber,
      priority_capture_rate: finiteNumber,
      priority_captured: z.number().int(),
      priority_opportunities: z.number().int(),
    })
    .optional(),
});

export const LinkSchema = z.object({
  source: z.number().int(),
  target: z.number().int(),
  range_km: finiteNumber,
});

export const TotalsSchema = z.object({
  steps: z.number().int(),
  total_voi: finiteNumber,
  bus_energy_wh: finiteNumber,
  tx_energy_wh: finiteNumber,
  imager_energy_wh: finiteNumber,
  active_energy_wh: finiteNumber,
  voi_per_joule: finiteNumber,
  voi_per_joule_tx_only: finiteNumber,
  sense_count: z.number().int(),
  tx_attempts: z.number().int(),
  transmissions: z.number().int(),
  priority_captured: z.number().int(),
  priority_opportunities: z.number().int(),
  priority_capture_rate: finiteNumber,
  mean_battery_wh: finiteNumber,
  min_battery_wh: finiteNumber,
  alive: z.number().int(),
  fleet_size: z.number().int(),
});

export const FrameSchema = z.object({
  step: z.number().int(),
  timestamp: z.string(),
  satellites: z.array(FrameSatelliteSchema),
  links: z.array(LinkSchema),
  totals: TotalsSchema,
});

export const StationSchema = z.object({
  name: z.string(),
  lat: finiteNumber,
  lon: finiteNumber,
  elevation_m: finiteNumber,
});

export const ProfileSatelliteSchema = z.object({
  norad_id: z.number().int(),
  name: z.string(),
  slot: z.number().int(),
  role: z.string(),
  instrument: z.string(),
  elements: z
    .object({
      name: z.string(),
      norad_id: z.number().int(),
      epoch: z.string(),
      age_hours: finiteNumber,
      fetched_at: z.string(),
      hash: z.string(),
    })
    .nullable()
    .optional(),
});

export const ProfileSchema = z.object({
  id: z.string(),
  name: z.string(),
  operator: z.string(),
  station: StationSchema,
  satellites: z.array(ProfileSatelliteSchema),
});

export const RuntimeStatusSchema = z.object({
  phase: z.enum(["idle", "loading", "ready", "error"]),
  detail: z.string(),
  error: z.string().nullable(),
  checkpoint: z.string(),
  device: z.string(),
  loaded_at: z.string().nullable(),
  load_seconds: finiteNumber.nullable(),
  parameters: z.number().int().nullable(),
  trainable_parameters: z.number().int().nullable().optional(),
  gate_temperatures: z.record(z.string(), finiteNumber),
  grid: z
    .object({ bins: z.number().int(), mission: z.string() })
    .nullable()
    .optional(),
});

export const StatusSchema = z.object({
  runtime: RuntimeStatusSchema,
  fleet_seed_error: z.string().nullable(),
  fleet_seeded_at: z.string().nullable(),
  profiles: z.array(z.string()),
  configuration: z.object({
    profile_id: z.string(),
    step_seconds: finiteNumber,
    stream_steps: z.number().int(),
    stream_interval_s: finiteNumber,
    isl_range_km: finiteNumber,
    elevation_threshold_deg: finiteNumber,
    battery_max_wh: finiteNumber,
    energy_penalty_lambda: finiteNumber,
    device: z.string(),
  }),
  server_timestamp: z.string(),
});

export const SatelliteReportSchema = z.object({
  norad_id: z.number().int(),
  name: z.string(),
  role: z.string(),
  instrument: z.string(),
  steps: z.number().int(),
  sense_count: z.number().int(),
  transmissions: z.number().int(),
  tx_attempts: z.number().int(),
  blocked_transmissions: z.number().int(),
  visible_steps: z.number().int(),
  total_voi: finiteNumber,
  bus_energy_wh: finiteNumber,
  tx_energy_wh: finiteNumber,
  imager_energy_wh: finiteNumber,
  active_energy_wh: finiteNumber,
  voi_per_joule: finiteNumber,
  voi_per_joule_tx_only: finiteNumber,
  priority_captured: z.number().int(),
  priority_opportunities: z.number().int(),
  priority_capture_rate: finiteNumber,
  battery_wh: finiteNumber,
  mean_battery_wh: finiteNumber,
  min_battery_wh: finiteNumber,
  alive: z.boolean(),
  mean_gates: z.record(z.string(), finiteNumber),
});

export const ReportSchema = z.object({
  profile: ProfileSchema,
  started_at: z.string(),
  step_seconds: finiteNumber,
  isl_range_km: finiteNumber,
  elevation_threshold_deg: finiteNumber,
  priority_threshold_voi: finiteNumber,
  totals: TotalsSchema,
  satellites: z.array(SatelliteReportSchema),
});

export type Station = z.infer<typeof StationSchema>;
export type GateReading = z.infer<typeof GateReadingSchema>;
export type FrameSatellite = z.infer<typeof FrameSatelliteSchema>;
export type Link = z.infer<typeof LinkSchema>;
export type Totals = z.infer<typeof TotalsSchema>;
export type Frame = z.infer<typeof FrameSchema>;
export type Profile = z.infer<typeof ProfileSchema>;
export type ProfileSatellite = z.infer<typeof ProfileSatelliteSchema>;
export type RuntimeStatus = z.infer<typeof RuntimeStatusSchema>;
export type Status = z.infer<typeof StatusSchema>;
export type SatelliteReport = z.infer<typeof SatelliteReportSchema>;
export type Report = z.infer<typeof ReportSchema>;

/** Warm-up and run phases surfaced to the operator while the policy loads. */
export type StreamPhase =
  | "idle"
  | "connecting"
  | "loading"
  | "propagating"
  | "streaming"
  | "complete"
  | "error";

/** Decision state a satellite is in, used for colour and legend. */
export type DecisionState = "transmitting" | "leader" | "sensing" | "contact" | "idle" | "dead";

export function decisionState(satellite: FrameSatellite): DecisionState {
  if (!satellite.alive) return "dead";
  if (satellite.transmitting) return "transmitting";
  if (satellite.is_leader) return "leader";
  if (satellite.sense) return "sensing";
  if (satellite.visible) return "contact";
  return "idle";
}
