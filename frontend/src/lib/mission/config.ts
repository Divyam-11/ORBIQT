import { LinkBudgetConfigSchema } from "@/lib/api/schemas";
import type { LinkBudgetConfig, MissionConfigResponse, SatelliteCatalogEntry, StationCatalogEntry } from "@/lib/api/types";

function stationForSatellite(catalog: MissionConfigResponse, satellite: SatelliteCatalogEntry): StationCatalogEntry {
  return catalog.stations.find((station) => station.id === satellite.station_id) ?? catalog.stations[0];
}

export function missionConfigFromCatalog(catalog: MissionConfigResponse, satelliteName?: string): LinkBudgetConfig {
  const satellite = catalog.satellites.find((item) => !satelliteName || item.name.toLowerCase() === satelliteName.trim().toLowerCase()) ?? catalog.satellites[0];
  const station = stationForSatellite(catalog, satellite);
  if (!satellite || !station) throw new Error("The backend mission catalog is empty.");
  return {
    lat: station.lat,
    lon: station.lon,
    elevation_m: station.elevation_m,
    freq_ghz: satellite.freq_ghz,
    eirp_dbw: satellite.eirp_dbw,
    g_t_dbk: station.g_t_dbk,
    station_id: station.id,
    satellite_name: satellite.name,
  };
}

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
    station_id: config.station_id.trim(),
    satellite_name: config.satellite_name.trim(),
  });
}

export function formatConfigValue(value: number, digits = 2) {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: digits }).format(value);
}
