from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.services.space_weather as space_weather_module
import app.services.weather as weather_module
from app.api import legacy
from app.config import Settings
from app.db import Database
from app.ingest import environment
from app.ingest.catalog import SpaceWeatherConfig
from app.ingest.tle import TLEStore
from app.services.catalog import CatalogService
from app.services.container import build_services
from app.services.space_weather import SpaceWeatherService
from app.services.weather import WeatherService


UTC = timezone.utc


def _response(payload: object) -> SimpleNamespace:
    return SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: payload,
    )


def _config() -> SpaceWeatherConfig:
    return SpaceWeatherConfig(
        f107_url="https://noaa.test/f107.json",
        kp_url="https://noaa.test/kp.json",
    )


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        database_path=str(tmp_path / "space-weather.db"),
        space_weather_cache_dir=str(tmp_path / "cache"),
    )


def test_series_for_uses_noaa_values_for_the_pass_date(monkeypatch, tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_get(url: str, *args, **kwargs):
        del args, kwargs
        calls.append(url)
        if url.endswith("f107.json"):
            return _response([{"time_tag": "2026-08-27T17:00:00", "flux": 104.5}])
        return _response(
            [
                {"time_tag": "2026-08-27T12:00:00", "Kp": 2.33},
                {"time_tag": "2026-08-27T15:00:00", "Kp": 2.67},
            ]
        )

    monkeypatch.setattr(environment, "http_get", fake_get)
    settings = _settings(tmp_path)
    service = SpaceWeatherService(Database(settings.database_path), settings, config=_config())

    series, provenance = service.series_for(
        datetime(2026, 8, 27, 12, 0, tzinfo=UTC),
        datetime(2026, 8, 27, 12, 2, tzinfo=UTC),
    )

    assert len(calls) == 2
    assert {sample["f107_flux"] for sample in series.values()} == {104.5}
    # Kp is held for the short pass; it is never linearly interpolated.
    assert len({sample["k_index"] for sample in series.values()}) == 1
    assert provenance["source"] == "noaa_swpc"
    assert provenance["observation_date"] == "2026-08-27"
    assert provenance["degraded"] is False
    assert provenance["retrieved_at"]


def test_current_is_cached_without_refetching(monkeypatch, tmp_path: Path) -> None:
    calls: list[str] = []

    def fake_get(url: str, *args, **kwargs):
        del args, kwargs
        calls.append(url)
        if url.endswith("f107.json"):
            return _response([{"time_tag": "2026-08-27T17:00:00", "flux": 107.0}])
        return _response([{"time_tag": "2026-08-27T18:00:00", "Kp": 1.67}])

    monkeypatch.setattr(environment, "http_get", fake_get)
    monkeypatch.setattr(
        space_weather_module,
        "utc_now",
        lambda: datetime(2026, 8, 27, 18, 5, tzinfo=UTC),
    )
    settings = _settings(tmp_path)
    service = SpaceWeatherService(Database(settings.database_path), settings, config=_config())

    first, first_provenance = service.current()
    second, second_provenance = service.current()

    assert len(calls) == 2
    assert first == second == {"f107_flux": 107.0, "k_index": 1.67}
    assert first_provenance == second_provenance


def test_service_container_uses_runtime_space_weather_cache_setting(monkeypatch, tmp_path: Path) -> None:
    """The runtime cache setting must win over the historical catalog path."""

    # Container construction normally bootstraps TLEs from cache/provider. Keep
    # this focused regression offline; the cache wiring itself is under test.
    monkeypatch.setattr(TLEStore, "bootstrap_from_catalog", lambda self: {})
    configured_cache = tmp_path / "runtime-space-weather"
    settings = Settings(
        database_path=str(tmp_path / "container.db"),
        space_weather_cache_dir=str(configured_cache),
    )

    services = build_services(settings)

    assert services.space_weather.cache_dir == configured_cache


def test_unreachable_noaa_falls_back_to_training_means(monkeypatch, tmp_path: Path) -> None:
    def fail_get(*args, **kwargs):
        raise requests.RequestException("NOAA SWPC offline")

    monkeypatch.setattr(environment, "http_get", fail_get)
    monkeypatch.setattr(
        space_weather_module,
        "utc_now",
        lambda: datetime(2026, 8, 27, 18, 5, tzinfo=UTC),
    )
    settings = _settings(tmp_path)
    service = SpaceWeatherService(Database(settings.database_path), settings, config=_config())

    values, provenance = service.current()

    assert values == {"f107_flux": 103.2, "k_index": 1.76}
    assert provenance["source"] == "nominal_fallback"
    assert provenance["degraded"] is True
    assert provenance["observation_date"] is None
    assert provenance["cache_provenance"] == {"f107": "missing", "kp": "missing"}


def test_missing_flux_is_partial_and_does_not_crash(monkeypatch, tmp_path: Path) -> None:
    def fake_get(url: str, *args, **kwargs):
        del args, kwargs
        if url.endswith("f107.json"):
            return _response([{"time_tag": "2026-08-27T17:00:00"}])
        return _response([{"time_tag": "2026-08-27T18:00:00", "Kp": 3.33}])

    monkeypatch.setattr(environment, "http_get", fake_get)
    monkeypatch.setattr(
        space_weather_module,
        "utc_now",
        lambda: datetime(2026, 8, 27, 18, 5, tzinfo=UTC),
    )
    settings = _settings(tmp_path)
    service = SpaceWeatherService(Database(settings.database_path), settings, config=_config())

    values, provenance = service.current()

    assert values == {"f107_flux": 103.2, "k_index": 3.33}
    assert provenance["source"] == "noaa_swpc"
    assert provenance["source_detail"] == "noaa_swpc_kp_only+nominal_fallback_f107"
    assert provenance["degraded"] is True


def test_expired_cache_is_refetched(monkeypatch, tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    window_start = date(2026, 8, 13)
    window_end = date(2026, 8, 27)
    old_f107 = environment._space_weather_cache_file(cache_dir, "f107", window_start, window_end)
    old_kp = environment._space_weather_cache_file(cache_dir, "kp", window_start, window_end)
    old_f107.write_text('[{"time_tag":"2026-08-27T17:00:00","flux":99.0}]', encoding="utf-8")
    old_kp.write_text('[{"time_tag":"2026-08-27T18:00:00","Kp":1.0}]', encoding="utf-8")
    expired_at = (datetime.now(UTC) - timedelta(days=2)).timestamp()
    os.utime(old_f107, (expired_at, expired_at))
    os.utime(old_kp, (expired_at, expired_at))
    calls: list[str] = []

    def fake_get(url: str, *args, **kwargs):
        del args, kwargs
        calls.append(url)
        if url.endswith("f107.json"):
            return _response([{"time_tag": "2026-08-27T17:00:00", "flux": 111.0}])
        return _response([{"time_tag": "2026-08-27T18:00:00", "Kp": 2.67}])

    monkeypatch.setattr(environment, "http_get", fake_get)
    monkeypatch.setattr(
        space_weather_module,
        "utc_now",
        lambda: datetime(2026, 8, 27, 18, 5, tzinfo=UTC),
    )
    settings = _settings(tmp_path)
    service = SpaceWeatherService(Database(settings.database_path), settings, config=_config())

    values, provenance = service.current()

    assert len(calls) == 2
    assert values == {"f107_flux": 111.0, "k_index": 2.67}
    assert provenance["source"] == "noaa_swpc"


def test_noaa_failure_keeps_simulate_pass_available(monkeypatch, tmp_path: Path) -> None:
    def fail_noaa(*args, **kwargs):
        raise requests.RequestException("NOAA SWPC offline")

    monkeypatch.setattr(environment, "http_get", fail_noaa)
    monkeypatch.setattr(weather_module.requests, "get", fail_noaa)
    settings = Settings(
        database_path=str(tmp_path / "api.db"),
        tle_max_age_hours=100000.0,
        tle_warn_age_hours=100000.0,
        live_weather_enabled=True,
        space_weather_cache_dir=str(tmp_path / "cache"),
    )
    database = Database(settings.database_path)
    tle_store = TLEStore(database, settings=settings)
    tle_store.register(
        "ISS (ZARYA)",
        25544,
        "1 25544U 98067A   26239.14379413  .00008717  00000+0  16243-3 0  9995",
        "2 25544  51.6326 308.8886 0007697  87.8986 272.2885 15.49649978582754",
    )
    services = SimpleNamespace(
        settings=settings,
        catalog=CatalogService(),
        tle_store=tle_store,
        weather=WeatherService(database, settings),
        space_weather=SpaceWeatherService(database, settings, config=_config()),
        ranker=None,
        ranker_status="fallback",
    )
    app = FastAPI()
    app.state.services = services
    app.include_router(legacy.router)

    response = TestClient(app).post("/simulate-pass", json={"satellite_name": "ISS (ZARYA)"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["space_weather"]["source"] == "nominal_fallback"
    assert payload["space_weather"]["degraded"] is True
    assert payload["data_provenance"]["space_weather"] == "nominal_fallback"
    assert {row["space_weather_source"] for row in payload["pass_data"]} == {"nominal_fallback"}
    assert {row["f107_flux"] for row in payload["pass_data"]} == {103.2}
    assert {row["k_index"] for row in payload["pass_data"]} == {1.76}
