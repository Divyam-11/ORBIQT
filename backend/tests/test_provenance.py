from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.services.legacy as legacy_service
from app.api import inference
from app.config import LinkBudgetConfig, Settings
from app.db import Database
from app.services.catalog import CatalogService


UTC = timezone.utc


def _snapshot() -> SimpleNamespace:
    epoch = datetime.now(UTC) - timedelta(hours=12)
    return SimpleNamespace(
        name="SDGSAT-1",
        norad_id=49387,
        epoch=epoch,
        fetched_at=datetime.now(UTC),
        source="celestrak",
        age_hours=12.0,
        freshness="fresh",
        max_age_hours=72.0,
    )


def _pass_frame() -> pd.DataFrame:
    frame = pd.DataFrame(
        {
            "timestamp": [f"2026-08-27T10:0{minute}:00+00:00" for minute in range(5)],
            "minute_offset": list(range(5)),
            "slant_range_km": [900.0, 850.0, 800.0, 850.0, 900.0],
            "elevation_deg": [5.0, 15.0, 30.0, 15.0, 5.0],
            "rain_rate_mmh": [0.0] * 5,
            "humidity": [50.0] * 5,
            "cloud_cover": [0.0] * 5,
            "f107_flux": [103.2] * 5,
            "k_index": [1.76] * 5,
            "snr_db": [1.0] * 5,
            "fspl_db": [1.0] * 5,
            "l_atm_db": [1.0] * 5,
            "cn0_dbhz": [1.0] * 5,
            "sat_lat": [40.0] * 5,
            "sat_lon": [116.0] * 5,
            "capacity_bytes": [100.0, 200.0, 300.0, 200.0, 100.0],
            "bandwidth_hz": [370_000_000.0] * 5,
            "modcod": ["LDPC-7/8"] * 5,
            "modulation": ["8PSK"] * 5,
            "coding": ["LDPC-7/8"] * 5,
            "link_margin_db": [1.0] * 5,
            "snr_source": ["physics_only"] * 5,
        }
    )
    frame.attrs["weather_provenance"] = {
        "source": "open_meteo_forecast",
        "retrieved_at": datetime.now(UTC).isoformat(),
        "valid_until": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
        "degraded": False,
    }
    frame.attrs["space_weather_provenance"] = {
        "source": "nominal_fallback",
        "retrieved_at": datetime.now(UTC).isoformat(),
        "degraded": True,
        "source_detail": "nominal_fallback",
    }
    return frame


def test_simulate_pass_returns_one_traceable_provenance_contract(monkeypatch, tmp_path) -> None:
    settings = Settings(database_path=str(tmp_path / "provenance.db"))
    catalog = CatalogService()
    snapshot = _snapshot()

    class TleStore:
        def snapshot(self, name):
            assert name == "SDGSAT-1"
            return snapshot

        def metadata(self, name):
            return {"name": name, "source": snapshot.source, "epoch": snapshot.epoch.isoformat()}

    services = SimpleNamespace(
        settings=settings,
        catalog=catalog,
        tle_store=TleStore(),
        ranker=None,
        ranker_status="retraining_for_new_roster",
    )
    monkeypatch.setattr(legacy_service, "fetch_live_api_pass", lambda *_args, **_kwargs: _pass_frame())

    result = legacy_service.simulate_pass(services, LinkBudgetConfig(satellite_name="SDGSAT-1"))
    provenance = result["provenance"]

    assert set(provenance) == {"tle", "weather", "space_weather", "catalog", "model", "overall_freshness"}
    assert provenance["overall_freshness"] == "stale"
    for key in ("tle", "weather", "space_weather"):
        assert provenance[key]["retrieved_at"]
        assert set(provenance[key]) == {
            "source",
            "retrieved_at",
            "valid_until",
            "age_seconds",
            "freshness",
            "degraded",
            "detail",
        }
    assert provenance["catalog"]["station_id"] == "miyun"
    assert provenance["catalog"]["satellite"] == "SDGSAT-1"
    assert provenance["catalog"]["retrieved_at"]
    assert provenance["model"]["retrieved_at"]
    assert provenance["catalog"]["source"]["station"] == catalog.station("miyun").source
    assert provenance["catalog"]["source"]["satellite"] == catalog.satellite("SDGSAT-1").source
    assert "assumption-based" in provenance["catalog"]["bandwidth_assumption"]
    assert provenance["model"]["source"] == "physics_fallback"
    assert provenance["model"]["ranker_status"] == "retraining_for_new_roster"


def test_inference_history_keeps_the_prediction_provenance(tmp_path) -> None:
    database = Database(str(tmp_path / "history.db"))
    app = FastAPI()
    app.state.services = SimpleNamespace(db=database)
    app.include_router(inference.router)
    provenance = {
        "tle": {"source": "celestrak", "retrieved_at": "2026-08-27T10:00:00+00:00"},
        "weather": {"source": "open_meteo_forecast", "retrieved_at": "2026-08-27T10:00:00+00:00"},
        "space_weather": {"source": "noaa_swpc", "retrieved_at": "2026-08-27T10:00:00+00:00"},
        "catalog": {"station_id": "miyun", "satellite": "SDGSAT-1"},
        "model": {"version": "physics-fallback", "source": "physics_fallback"},
        "overall_freshness": "fresh",
    }
    record = {"id": "run-1", "runAt": "2026-08-27T10:01:00+00:00", "satellite": "SDGSAT-1", "provenance": provenance}

    client = TestClient(app)
    stored = client.post("/api/inference/backfill", json={"records": [record], "events": []})
    assert stored.status_code == 200
    history = client.get("/api/inference/history").json()

    assert history["records"][0]["provenance"] == provenance
