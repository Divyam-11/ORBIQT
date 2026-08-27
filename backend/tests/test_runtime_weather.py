from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import legacy
from app.config import LinkBudgetConfig, Settings
from app.db import Database
from app.ingest.catalog import StationConfig
from app.ingest.tle import TLEStore
from app.services.catalog import CatalogService
from app.services.weather import WeatherService


UTC = timezone.utc
STATION = StationConfig(
    id="kmitl",
    lat=13.7276519,
    lon=100.7768016,
    elevation_m=7.0,
    min_elevation_deg=10.0,
    name="IAAI / KMITL, Thailand",
    g_t_dbk=-17.07,
    polarization_loss_db=3.0,
    source="test",
)


def _forecast_response() -> SimpleNamespace:
    return SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {
            "hourly": {
                "time": [
                    "2026-08-27T10:00:00",
                    "2026-08-27T10:01:00",
                    "2026-08-27T10:02:00",
                ],
                "rain": [0.1, 0.4, 0.8],
                "relative_humidity_2m": [70, 80, 90],
                "cloud_cover": [20, 40, 60],
                "temperature_2m": [25, 25, 26],
            }
        },
    )


def test_series_for_interpolates_one_forecast_request_to_minutes(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return _forecast_response()

    monkeypatch.setattr("app.services.weather.requests.get", fake_get)
    settings = Settings(database_path=str(tmp_path / "weather.db"), live_weather_enabled=True)
    service = WeatherService(Database(settings.database_path), settings)

    series, provenance = service.series_for(
        STATION,
        datetime(2026, 8, 27, 10, 0, tzinfo=UTC),
        datetime(2026, 8, 27, 10, 2, tzinfo=UTC),
    )

    assert len(calls) == 1
    assert [series[key]["humidity"] for key in sorted(series)] == [70.0, 80.0, 90.0]
    assert [series[key]["rain_rate_mmh"] for key in sorted(series)] == [0.1, 0.4, 0.8]
    assert provenance["source"] == "open_meteo_forecast"
    assert provenance["station_id"] == "kmitl"
    assert provenance["degraded"] is False
    assert provenance["retrieved_at"]
    assert provenance["valid_from"] == "2026-08-27T10:00:00+00:00"
    assert provenance["valid_until"] == "2026-08-27T10:02:00+00:00"


def test_series_for_keeps_hourly_brackets_for_short_passes(monkeypatch, tmp_path: Path) -> None:
    response = SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {
            "hourly": {
                "time": ["2026-08-27T10:00:00", "2026-08-27T11:00:00"],
                "rain": [0.0, 1.0],
                "relative_humidity_2m": [70, 90],
                "cloud_cover": [20, 60],
            }
        },
    )
    calls: list[object] = []
    monkeypatch.setattr(
        "app.services.weather.requests.get",
        lambda url, **kwargs: calls.append((url, kwargs)) or response,
    )
    settings = Settings(database_path=str(tmp_path / "weather.db"), live_weather_enabled=True)
    service = WeatherService(Database(settings.database_path), settings)

    series, _provenance = service.series_for(
        STATION,
        datetime(2026, 8, 27, 10, 30, tzinfo=UTC),
        datetime(2026, 8, 27, 10, 32, tzinfo=UTC),
    )

    assert len(calls) == 1
    assert [series[key]["humidity"] for key in sorted(series)] == [80.0, 80.33333333333333, 80.66666666666667]


def test_snapshot_for_uses_live_forecast_and_in_memory_cache(monkeypatch, tmp_path: Path) -> None:
    calls: list[object] = []
    monkeypatch.setattr(
        "app.services.weather.requests.get",
        lambda url, **kwargs: calls.append((url, kwargs)) or _forecast_response(),
    )
    settings = Settings(database_path=str(tmp_path / "weather.db"), live_weather_enabled=True)
    service = WeatherService(Database(settings.database_path), settings)
    valid_time = datetime(2026, 8, 27, 10, 1, 30, tzinfo=UTC)

    first = service.snapshot_for(STATION, valid_time)
    second = service.snapshot_for(STATION, valid_time)

    assert len(calls) == 1
    assert first is second
    assert first["source"] == "open_meteo_forecast"
    assert first["degraded"] is False
    assert first["humidity"] == 80.0


def test_missing_hourly_payload_uses_labelled_fallback(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "app.services.weather.requests.get",
        lambda *args, **kwargs: SimpleNamespace(raise_for_status=lambda: None, json=lambda: {}),
    )
    settings = Settings(
        database_path=str(tmp_path / "weather.db"),
        live_weather_enabled=True,
        nominal_rain_rate_mmh=1.25,
        nominal_humidity=81.0,
        nominal_cloud_cover=68.0,
    )
    service = WeatherService(Database(settings.database_path), settings)

    series, provenance = service.series_for(
        STATION,
        datetime(2026, 8, 27, 10, 0, tzinfo=UTC),
        datetime(2026, 8, 27, 10, 1, tzinfo=UTC),
    )

    assert provenance["source"] == "nominal_fallback"
    assert provenance["degraded"] is True
    assert series["2026-08-27T10:00:00+00:00"]["humidity"] == 81.0
    assert series["2026-08-27T10:01:00+00:00"]["cloud_cover"] == 68.0


def test_provider_failure_returns_nominal_fallback_and_http_200(monkeypatch, tmp_path: Path) -> None:
    def fail_get(*args, **kwargs):
        raise requests.RequestException("Open-Meteo offline")

    monkeypatch.setattr("app.services.weather.requests.get", fail_get)
    settings = Settings(
        database_path=str(tmp_path / "weather.db"),
        tle_max_age_hours=100000.0,
        tle_warn_age_hours=100000.0,
        live_weather_enabled=True,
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
        ranker=None,
        ranker_status="fallback",
    )
    app = FastAPI()
    app.state.services = services
    app.include_router(legacy.router)

    response = TestClient(app).post("/simulate-pass", json={"satellite_name": "ISS (ZARYA)"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["weather"]["source"] == "nominal_fallback"
    assert payload["weather"]["degraded"] is True
    assert payload["data_provenance"]["weather"] == "nominal_fallback"
    assert payload["pass_data"]
    assert {record["weather_source"] for record in payload["pass_data"]} == {"nominal_fallback"}
