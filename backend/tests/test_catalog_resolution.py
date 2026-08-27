from __future__ import annotations

from pathlib import Path

import pytest

from app.config import LinkBudgetConfig
from app.services.catalog import CatalogService, resolve_link_budget
from app.services.linkbudget import link_budget


@pytest.fixture()
def catalog() -> CatalogService:
    return CatalogService(Path(__file__).parents[1] / "config" / "dataset.yaml")


def test_catalog_resolves_each_satellite_to_declared_station(catalog: CatalogService) -> None:
    iss, iss_station, _ = resolve_link_budget(catalog, LinkBudgetConfig(satellite_name="ISS (ZARYA)"))
    sdgsat, sdgsat_station, _ = resolve_link_budget(catalog, LinkBudgetConfig(satellite_name="SDGSAT-1"))

    assert iss.freq_ghz == pytest.approx(0.1458)
    assert iss.station_id == iss_station.id == "kmitl"
    assert sdgsat.station_id == sdgsat_station.id == "miyun"
    assert iss.bandwidth_hz == pytest.approx(10_000)
    assert sdgsat.bandwidth_hz == pytest.approx(370_000_000)
    mission = catalog.mission_config()
    assert mission["stations"][0]["source"]
    assert mission["satellites"][1]["bandwidth_assumption"]


def test_catalog_ignores_conflicting_physical_request_values(catalog: CatalogService) -> None:
    resolved, _station, _satellite = resolve_link_budget(
        catalog,
        LinkBudgetConfig(
            satellite_name="ISS (ZARYA)",
            freq_ghz=12.0,
            eirp_dbw=50.0,
            bandwidth_hz=36_000_000,
        ),
    )

    assert resolved.freq_ghz == pytest.approx(0.1458)
    assert resolved.eirp_dbw == pytest.approx(14.0)
    assert resolved.bandwidth_hz == pytest.approx(10_000)


def test_unknown_station_error_includes_a_real_station(catalog: CatalogService) -> None:
    with pytest.raises(KeyError, match="kmitl|miyun"):
        resolve_link_budget(catalog, LinkBudgetConfig(satellite_name="ISS (ZARYA)", station_id="unknown"))


def test_non_nominal_pairing_is_allowed_but_marked(catalog: CatalogService) -> None:
    resolved, station, satellite = resolve_link_budget(
        catalog,
        LinkBudgetConfig(satellite_name="ISS (ZARYA)", station_id="miyun"),
    )

    assert (resolved.station_id, station.id, satellite.name) == ("miyun", "miyun", "ISS (ZARYA)")
    assert resolved.pairing == "non_nominal"


def test_analog_voice_does_not_receive_a_digital_throughput(catalog: CatalogService) -> None:
    resolved, _station, _satellite = resolve_link_budget(catalog, LinkBudgetConfig(satellite_name="ISS (ZARYA)"))
    result = link_budget(2_000.0, 45.0, resolved)

    assert result.modcod == "FM-voice"
    assert result.bitrate_bps is None
    assert result.spectral_efficiency is None
