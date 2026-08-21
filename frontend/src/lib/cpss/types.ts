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
  /** Station this satellite is currently best placed to talk to. */
  station: z.string().optional(),
  station_index: z.number().int().optional(),
  visible: z.boolean(),
  eclipse: z.boolean(),
  battery_wh: finiteNumber,
  alive: z.boolean(),
  tile_class: z.string(),
  tile_voi: finiteNumber,
  is_priority: z.boolean(),
  gates: GateReadingSchema,
  /** P(this link clears the modem threshold) at the current elevation. */
  decode_probability: finiteNumber.optional(),
  predicted_best_snr: finiteNumber.optional(),
  /** Acquisitions waiting in the downlink buffer, and the head of the queue. */
  buffered: z.number().int().optional(),
  held_request_id: z.number().int().nullable().optional(),
  held_priority: finiteNumber.optional(),
  held_age_steps: z.number().int().optional(),
  is_leader: z.boolean(),
  sense: z.boolean(),
  transmit_intent: z.boolean(),
  transmitting: z.boolean(),
  /** Whether the frame survived the channel. Null when nothing was keyed. */
  decoded: z.boolean().nullable().optional(),
  request_served: z.number().int().nullable().optional(),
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

/**
 * A gate's distribution across a run.
 *
 * Reported alongside the mean because a mean cannot distinguish a gate that
 * decides from a gate frozen at a constant — which is precisely the defect the
 * corrected checkpoint was trained to fix.
 */
export const GateActivitySchema = z.object({
  mean: finiteNumber,
  std: finiteNumber,
  min: finiteNumber,
  max: finiteNumber,
  open_rate: finiteNumber,
  active: z.boolean(),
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
  decode_failures: z.number().int().optional(),
  decode_rate: finiteNumber.optional(),
  empty_transmissions: z.number().int().optional(),
  duplicates: z.number().int().optional(),
  requests_served: z.number().int().optional(),
  acquisitions: z.number().int().optional(),
  contacts_by_station: z.record(z.string(), z.number().int()).optional(),
  contention_groups: z.number().int().optional(),
  contention_groups_isl_connected: z.number().int().optional(),
  gate_activity: z.record(z.string(), GateActivitySchema).optional(),
});

export const ContentionSchema = z.object({
  groups: z.number().int(),
  isl_connected: z.number().int(),
  detail: z
    .array(
      z.object({
        request_id: z.number().int(),
        members: z.array(z.string()),
        isl_connected: z.boolean(),
        outstanding: z.boolean(),
      }),
    )
    .optional(),
});

export const DemandSchema = z.object({
  active: z.number().int(),
  outstanding: z.number().int(),
  generated: z.number().int(),
  satisfied: z.number().int(),
  expired: z.number().int(),
});

export const FrameSchema = z.object({
  step: z.number().int(),
  timestamp: z.string(),
  satellites: z.array(FrameSatelliteSchema),
  links: z.array(LinkSchema),
  contention: ContentionSchema.optional(),
  demand: DemandSchema.optional(),
  totals: TotalsSchema,
});

export const StationSchema = z.object({
  name: z.string(),
  lat: finiteNumber,
  lon: finiteNumber,
  elevation_m: finiteNumber,
  slot: z.number().int().optional(),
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
  /** The primary site, kept for clients that predate the ground segment. */
  station: StationSchema,
  /** Every station the fleet may downlink to, best-placed one per satellite. */
  stations: z.array(StationSchema).default([]),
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
  /** Observation contract the loaded checkpoint was trained against. */
  schema_version: z.number().int().nullable().optional(),
  decision_rule: z.string().optional(),
  coordination_source: z.string().optional(),
  trained_epochs: z.number().int().nullable().optional(),
  log_tau: finiteNumber.nullable().optional(),
  env_schema: z.record(z.string(), z.unknown()).optional(),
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
    channel_model: z.string().optional(),
    link_bandwidth_hz: finiteNumber.optional(),
    decode_required_snr_db: finiteNumber.optional(),
    gs_sync_delay_steps: z.number().int().optional(),
    novelty_history_steps: z.number().int().optional(),
    demand_requests: z.number().int().optional(),
    demand_footprint_deg: finiteNumber.optional(),
    seed: z.number().int().optional(),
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
  gate_activity: z.record(z.string(), GateActivitySchema).optional(),
  acquisitions: z.number().int().optional(),
  decode_failures: z.number().int().optional(),
  decode_rate: finiteNumber.optional(),
  empty_transmissions: z.number().int().optional(),
  duplicates: z.number().int().optional(),
  requests_served: z.number().int().optional(),
  contacts_by_station: z.record(z.string(), z.number().int()).optional(),
});

export const ReportSchema = z.object({
  profile: ProfileSchema,
  started_at: z.string(),
  step_seconds: finiteNumber,
  isl_range_km: finiteNumber,
  elevation_threshold_deg: finiteNumber,
  priority_threshold_voi: finiteNumber,
  environment: z.record(z.string(), z.unknown()).optional(),
  demand: DemandSchema.optional(),
  stations: z.array(StationSchema).optional(),
  totals: TotalsSchema,
  satellites: z.array(SatelliteReportSchema),
});

export type Station = z.infer<typeof StationSchema>;
export type GateActivity = z.infer<typeof GateActivitySchema>;
export type Contention = z.infer<typeof ContentionSchema>;
export type Demand = z.infer<typeof DemandSchema>;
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
