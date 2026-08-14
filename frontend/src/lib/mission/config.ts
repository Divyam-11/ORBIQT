import { LinkBudgetConfigSchema } from "@/lib/api/schemas";
import type { LinkBudgetConfig } from "@/lib/api/types";

export const DEFAULT_MISSION_CONFIG: LinkBudgetConfig = {
  lat: 30.3398,
  lon: 76.3869,
  elevation_m: 250,
  freq_ghz: 12,
  eirp_dbw: 50,
  g_t_dbk: 15,
  satellite_name: "SENTINEL-1A",
};

export function validateMissionConfig(config: LinkBudgetConfig) {
  return LinkBudgetConfigSchema.safeParse(config);
}

export function missionConfigKey(config: LinkBudgetConfig) {
  return JSON.stringify({
    lat: Number(config.lat.toFixed(6)),
    lon: Number(config.lon.toFixed(6)),
    elevation_m: Number(config.elevation_m.toFixed(3)),
    freq_ghz: Number(config.freq_ghz.toFixed(6)),
    eirp_dbw: Number(config.eirp_dbw.toFixed(3)),
    g_t_dbk: Number(config.g_t_dbk.toFixed(3)),
    satellite_name: config.satellite_name.trim(),
  });
}

export function formatConfigValue(value: number, digits = 2) {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(value);
}
