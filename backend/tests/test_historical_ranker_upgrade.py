from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

try:
    import data_pipeline as pipeline
    from train_xgboost import chronological_split, load_training_frame
except ModuleNotFoundError:  # pragma: no cover - supports repository-root pytest runs
    from backend import data_pipeline as pipeline
    from backend.train_xgboost import chronological_split, load_training_frame


def test_default_config_is_multi_target_and_multi_station():
    config = pipeline.load_dataset_config(Path(__file__).parents[1] / "config" / "dataset.yaml")

    assert {satellite.norad_id for satellite in config.satellites} == {25544, 39634}
    assert {station.id for station in config.stations} == {"patiala", "bengaluru"}
    assert config.satellites[0].bandwidth_hz == 25000
    assert config.satellites[1].bandwidth_hz == 36000000


def test_frequency_aware_rain_model_distinguishes_vhf_and_ku():
    iss_rain, _ = pipeline.calculate_atmospheric_components(30.0, 76.0, 0.1458, 30.0, 10.0, 70.0)
    ku_rain, _ = pipeline.calculate_atmospheric_components(30.0, 76.0, 12.0, 30.0, 10.0, 70.0)

    assert iss_rain < 1e-3
    assert ku_rain > 0.1
    assert ku_rain > iss_rain * 1000


def test_tle_fetch_caches_real_response_and_uses_cache_offline(monkeypatch, tmp_path):
    tle_text = (
        "ISS (ZARYA)\n"
        "1 25544U 98067A   26228.00000000  .00010000  00000-0  18000-3 0  9999\n"
        "2 25544  51.6400 100.0000 0005000 120.0000 240.0000 15.50000000123456\n"
    )
    response = SimpleNamespace(text=tle_text, status_code=200, raise_for_status=lambda: None)
    monkeypatch.setattr(pipeline, "_http_get", lambda url, timeout: response)

    fetched = pipeline.fetch_tle(25544, tmp_path)
    assert fetched.source == "celestrak"
    assert fetched.cache_path is not None and fetched.cache_path.exists()
    assert fetched.epoch.year == 2026

    def fail_fetch(url, timeout):
        raise OSError("offline")

    monkeypatch.setattr(pipeline, "_http_get", fail_fetch)
    cached = pipeline.fetch_tle(25544, tmp_path)
    assert cached.source == "cache"
    assert cached.line1 == fetched.line1


def test_chronological_split_keeps_passes_together_and_uses_new_labels(tmp_path):
    rows = []
    for pass_index in range(10):
        for sample_index in range(3):
            rows.append(
                {
                    "pass_id": f"25544_p{pass_index}",
                    "timestamp": f"2026-08-{pass_index + 1:02d}T00:0{sample_index}:00Z",
                    "satellite_norad": 25544 if pass_index % 2 == 0 else 39634,
                    "station_id": "patiala" if pass_index < 5 else "bengaluru",
                    "elevation_deg": 20.0 + sample_index * 20.0,
                    "slant_range_km": 1500.0,
                    "snr_db": float(sample_index + pass_index % 3),
                }
            )
    data_path = tmp_path / "dataset.csv"
    pd.DataFrame(rows).to_csv(data_path, index=False)

    frame = load_training_frame(data_path)
    train, test, info = chronological_split(frame)

    assert info["method"] == "chronological_by_pass_start"
    assert set(train["pass_id"]).isdisjoint(test["pass_id"])
    assert train["pass_start"].max() < test["pass_start"].min()
    assert "relevance" in frame.columns
    assert frame.groupby("pass_id")["relevance"].max().min() > 0
