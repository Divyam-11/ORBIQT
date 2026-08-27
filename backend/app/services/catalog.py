"""Runtime access to the station and satellite mission catalog."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import LinkBudgetConfig
from ..ingest.catalog import (
    DEFAULT_CONFIG_PATH,
    DatasetConfig,
    SatelliteConfig,
    StationConfig,
    load_dataset_config,
)


class CatalogService:
    """Stations and per-satellite RF parameters, loaded once from YAML."""

    def __init__(self, config_path: str | Path = DEFAULT_CONFIG_PATH) -> None:
        self.config_path = Path(config_path).expanduser().resolve()
        self.config: DatasetConfig = load_dataset_config(self.config_path)

    def stations(self) -> list[StationConfig]:
        return list(self.config.stations)

    def station(self, station_id: str) -> StationConfig:
        key = str(station_id).strip()
        for station in self.config.stations:
            if station.id.casefold() == key.casefold():
                return station
        suggestions = self._suggestions(key, (station.id for station in self.config.stations))
        detail = f"Unknown ground station '{key}'."
        if suggestions:
            detail += f" Did you mean: {', '.join(suggestions[:3])}?"
        else:
            detail += f" Available stations: {', '.join(station.id for station in self.config.stations)}."
        raise KeyError(detail)

    def satellites(self) -> list[SatelliteConfig]:
        return list(self.config.satellites)

    def satellite(self, name_or_norad: str | int) -> SatelliteConfig:
        key = str(name_or_norad).strip()
        for satellite in self.config.satellites:
            if satellite.name.casefold() == key.casefold():
                return satellite
            if key.isdigit() and satellite.norad_id == int(key):
                return satellite
        candidates = [satellite.name for satellite in self.config.satellites]
        suggestions = self._suggestions(key, candidates + [str(satellite.norad_id) for satellite in self.config.satellites])
        detail = f"Unknown catalog satellite '{key}'."
        if suggestions:
            detail += f" Did you mean: {', '.join(suggestions[:3])}?"
        else:
            detail += f" Available satellites: {', '.join(candidates)}."
        raise KeyError(detail)

    @staticmethod
    def _suggestions(value: str, candidates: list[str] | tuple[str, ...] | Any) -> list[str]:
        needle = value.casefold()
        return [candidate for candidate in candidates if needle in candidate.casefold() or candidate.casefold() in needle]

    def mission_config(self) -> dict[str, Any]:
        """Return the complete client-facing catalog payload."""

        return {
            "stations": [station.to_dict() for station in self.config.stations],
            "satellites": [satellite.to_dict() for satellite in self.config.satellites],
            "catalog_path": str(self.config_path),
            "source": "backend/config/dataset.yaml",
        }


def resolve_link_budget(
    catalog: CatalogService,
    config: LinkBudgetConfig,
) -> tuple[LinkBudgetConfig, StationConfig, SatelliteConfig]:
    """Resolve a client request against the authoritative mission catalog.

    A client may request a different station to explore geometry, but all
    physical station and spacecraft values come from the catalog.  The
    resulting request object carries the resolved values for downstream
    services and a ``pairing`` marker for response provenance.
    """

    satellite = catalog.satellite(config.satellite_name)
    requested_station_id = (config.station_id or "").strip()
    station = catalog.station(requested_station_id or satellite.station_id)
    pairing = "nominal" if station.id == satellite.station_id else "non_nominal"
    resolved = config.model_copy(
        update={
            "satellite_name": satellite.name,
            "station_id": station.id,
            "lat": station.lat,
            "lon": station.lon,
            "elevation_m": station.elevation_m,
            "g_t_dbk": station.g_t_dbk,
            "polarization_loss_db": station.polarization_loss_db,
            "freq_ghz": satellite.freq_ghz,
            "eirp_dbw": satellite.eirp_dbw,
            "bandwidth_hz": satellite.bandwidth_hz,
            "modulation": satellite.modulation or None,
            "coding": satellite.coding,
            "analog_voice": satellite.analog_voice,
            "bandwidth_assumption": satellite.bandwidth_assumption,
            "pairing": pairing,
        }
    )
    return resolved, station, satellite


def link_budget_provenance(
    requested: LinkBudgetConfig,
    resolved: LinkBudgetConfig,
    station: StationConfig,
    satellite: SatelliteConfig,
    catalog_path: str | Path,
) -> dict[str, Any]:
    """Describe catalog ownership and any ignored client overrides."""

    catalog_values = {
        "lat": station.lat,
        "lon": station.lon,
        "elevation_m": station.elevation_m,
        "g_t_dbk": station.g_t_dbk,
        "polarization_loss_db": station.polarization_loss_db,
        "freq_ghz": satellite.freq_ghz,
        "eirp_dbw": satellite.eirp_dbw,
        "bandwidth_hz": satellite.bandwidth_hz,
    }
    overrides: dict[str, dict[str, float]] = {}
    for field, catalog_value in catalog_values.items():
        requested_value = getattr(requested, field, None)
        if requested_value is None:
            continue
        if abs(float(requested_value) - float(catalog_value)) > 1e-9:
            overrides[field] = {"requested": float(requested_value), "catalog": float(catalog_value)}
    return {
        "catalog_path": str(Path(catalog_path).expanduser().resolve()),
        "station_id": station.id,
        "satellite_name": satellite.name,
        "satellite_norad": satellite.norad_id,
        "pairing": resolved.pairing or ("nominal" if station.id == satellite.station_id else "non_nominal"),
        "station_source": station.source,
        "satellite_source": satellite.source,
        "source": satellite.source,
        "bandwidth_assumption": satellite.bandwidth_assumption,
        "overrides": overrides,
    }
