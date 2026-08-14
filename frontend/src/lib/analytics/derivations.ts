import type { LinkBudgetConfig, PassMinute, PayloadWindow, SimulatePassResponse, WindowResult } from "@/lib/api/types";
import { isWindowAvailable } from "@/lib/api/types";

export type PayloadKey = "telemetry_1min" | "imagery_3min" | "sar_5min";

export const PAYLOADS: Array<{ key: PayloadKey; label: string; shortLabel: string; duration: number; description: string }> = [
  { key: "telemetry_1min", label: "Telemetry", shortLabel: "TEL", duration: 1, description: "Compact health and sensor packet." },
  { key: "imagery_3min", label: "Imagery dump", shortLabel: "IMG", duration: 3, description: "A balanced image transfer window." },
  { key: "sar_5min", label: "Full SAR", shortLabel: "SAR", duration: 5, description: "A sustained synthetic-aperture radar downlink." },
];

export const FEATURE_META: Record<string, { label: string; unit: string }> = {
  slant_range_km: { label: "Slant range", unit: "km" },
  elevation_deg: { label: "Elevation angle", unit: "°" },
  rain_rate_mmh: { label: "Rain rate", unit: "mm/h" },
  humidity: { label: "Humidity", unit: "%" },
  cloud_cover: { label: "Cloud cover", unit: "%" },
  f107_flux: { label: "F10.7 solar flux", unit: "sfu" },
  k_index: { label: "Planetary K-index", unit: "0–9" },
};

export function passBounds(passData: PassMinute[]) {
  const first = passData[0];
  const last = passData[passData.length - 1];
  return {
    start: first?.timestamp ?? "",
    end: last?.timestamp ?? "",
    duration: passData.length,
    maxOffset: last?.minute_offset ?? 0,
  };
}

export function windowEndOffset(window: WindowResult) {
  return window.start_minute_offset + window.duration_mins - 1;
}

export function windowMinutes(passData: PassMinute[], window: PayloadWindow) {
  if (!isWindowAvailable(window)) return [];
  const end = windowEndOffset(window);
  return passData.filter((minute) => minute.minute_offset >= window.start_minute_offset && minute.minute_offset <= end);
}

export function meanWindowRank(passData: PassMinute[], window: PayloadWindow) {
  const minutes = windowMinutes(passData, window);
  if (!minutes.length) return null;
  return minutes.reduce((sum, minute) => sum + minute.rank_score, 0) / minutes.length;
}

export function defaultPayloadKey(result: SimulatePassResponse): PayloadKey | null {
  const available = PAYLOADS.find((payload) => isWindowAvailable(result.payload_windows[payload.key]));
  return available?.key ?? null;
}

export function parseResponseSatellite(passId: string, fallback: string) {
  if (!passId.startsWith("LIVE_")) return fallback;
  const timestampIndex = passId.lastIndexOf("_20");
  return timestampIndex > 5 ? passId.slice(5, timestampIndex) : fallback;
}

export function buildScheduleExport(
  result: SimulatePassResponse,
  config: LinkBudgetConfig,
  payloadKey: PayloadKey,
) {
  const window = result.payload_windows[payloadKey];
  if (!isWindowAvailable(window)) return null;
  const minutes = windowMinutes(result.pass_data, window);
  const end = minutes[minutes.length - 1]?.timestamp ?? window.start_timestamp;
  return {
    satellite: parseResponseSatellite(result.pass_id, config.satellite_name),
    pass_id: result.pass_id,
    payload: PAYLOADS.find((payload) => payload.key === payloadKey)?.label ?? payloadKey,
    payload_key: payloadKey,
    ground_station: {
      lat: config.lat,
      lon: config.lon,
      elevation_m: config.elevation_m,
    },
    link_budget: {
      freq_ghz: config.freq_ghz,
      eirp_dbw: config.eirp_dbw,
      g_t_dbk: config.g_t_dbk,
    },
    start_utc: window.start_timestamp,
    end_utc: end,
    duration_mins: window.duration_mins,
    window_score: window.window_score,
    mean_rank_score: meanWindowRank(result.pass_data, window),
    generated_at_utc: new Date().toISOString(),
  };
}
