"""Offline coverage for the measured-data strategy and seeded generators."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from app.ingest.artifacts import extract_observation_artifacts
from app.ingest.satnogs import SatNOGSHarvester
from app.config import Settings
from app.db import Database
from app.main import create_app
from app.ml.capacity_dataset import derive_capacity_dataset
from app.ml.dataset import SEGMENT_SCHEMA, aggregate_segments, build_manifest, records_to_frame
from app.ml.gates import apply_quality_gates, evaluate_segment
from app.ml.realizations import sample_realisation
from app.ml.scenarios import generate_scenario, standard_library
from app.ml.serving import ResidualModelBundle
from app.ml.splits import assert_no_group_straddle, fit_station_offsets_train_only, split_chronological
from app.ml.train_snr_residual import train_dataset
from app.utils import utc_now
from scripts.build_capacity import build_capacity
from scripts.build_dataset import build_dataset, build_physics_records


def _record(index: int, *, pass_id: str = "pass-a", station_id: str = "station-a", measured: float = 12.0, predicted: float = 10.0) -> dict[str, object]:
    return {
        "pass_id": pass_id,
        "observation_id": f"obs-{pass_id}",
        "station_id": station_id,
        "satellite_norad": 33591,
        "timestamp": f"2025-01-01T00:{index:02d}:00Z",
        "elevation_deg": 50.5 + (index % 3) * 0.3,
        "azimuth_deg": 180.0 + index,
        "slant_range_km": 1200.0,
        "range_rate_km_s": -2.0,
        "frequency_hz": 137100000.0,
        "transmitter_type": "continuous_analogue",
        "bandwidth_hz": 40000.0,
        "station": {"id": station_id, "lat": 30.0, "lon": 76.0, "alt": 250.0},
        "station_obs_count": 20,
        "predicted_snr_db": predicted,
        "measured_snr_db": measured,
        "carrier_detected": True,
        "carrier_detect_fraction": 1.0,
        "noise_std_db": 0.5,
        "tle_age_hours": 2.0,
        "quality_flag": "GOOD",
        "extraction_source": "raw",
    }


def test_segment_contract_retains_raw_grain_and_residual():
    records = [_record(index) for index in range(5)]
    raw = records_to_frame(records)
    segments = aggregate_segments(raw)

    assert len(raw) == 5
    assert list(segments.columns) == SEGMENT_SCHEMA
    assert len(segments) == 1
    row = segments.iloc[0]
    assert row["n_samples"] == 5
    assert row["elevation_bin"] == 50
    assert row["residual_db"] == 2.0
    assert row["station_obs_count"] == 20
    assert row["extraction_source"] == "raw"


def test_quality_gates_are_auditable():
    flags = evaluate_segment(
        {
            "measured_snr_db": 1.0,
            "peak_offset": 1,
            "noise_std_db": 4.0,
            "elevation_deg_median": 3.0,
            "n_samples": 2,
            "tle_age_hours": 200.0,
            "quality_flag": "BAD",
            "parse_suspect": True,
            "station_obs_count": 1,
            "carrier_detect_fraction": 0.1,
        }
    )
    assert {"NO_CARRIER", "EDGE_PEAK", "UNSTABLE_NOISE", "LOW_ELEVATION", "SPARSE_SEGMENT", "STALE_TLE", "BAD_OBSERVATION", "PARSE_SUSPECT", "NEW_STATION", "INTERMITTENT"}.issubset(flags)

    good = apply_quality_gates(aggregate_segments([_record(index) for index in range(5)]))
    assert bool(good.iloc[0]["is_training_eligible"])
    assert good.iloc[0]["gate_flags"] == ""


def test_grouped_split_and_train_only_station_offsets():
    frame = pd.DataFrame(
        [
            {"pass_id": f"p-{index // 2}", "timestamp": f"2025-01-{index + 1:02d}T00:00:00Z", "station_id": "a", "elevation_deg_median": 50.0, "precip_mm_h": 0.0, "quality_flag": "GOOD", "residual_db": 2.0}
            for index in range(20)
        ]
        + [
            {"pass_id": "p-test", "timestamp": "2025-02-01T00:00:00Z", "station_id": "a", "elevation_deg_median": 50.0, "precip_mm_h": 0.0, "quality_flag": "GOOD", "residual_db": 100.0}
        ]
    )
    train, test = split_chronological(frame, frac=0.8)
    assert_no_group_straddle(train, test)
    assert not train.empty and not test.empty

    transformed_train, transformed, offsets = fit_station_offsets_train_only(train, {"test": frame.iloc[-1:]}, minimum_rows=10)
    assert offsets["a"] == 2.0
    assert transformed_train["station_baseline_offset_db"].iloc[0] == 2.0
    assert transformed["test"]["station_baseline_offset_db"].iloc[0] == 2.0


def test_artifact_fallback_keeps_status_only_non_numeric(tmp_path):
    fixture_path = Path(__file__).parent / "fixtures" / "satnogs" / "observation.json"
    observation = json.loads(fixture_path.read_text(encoding="utf-8"))
    extracted = extract_observation_artifacts(observation)
    assert extracted.extraction_source == "raw"
    assert extracted.has_numeric_label
    assert len(extracted.samples) == 3

    status_only = extract_observation_artifacts({"id": "status", "vetted_status": "failed", "waterfall_png": b"not-a-png"})
    assert status_only.extraction_source == "status_only"
    assert not status_only.has_numeric_label
    assert status_only.quality_flag == "STATUS_ONLY"
    assert status_only.diagnostics["parse_suspect"] is True

    db = Database(tmp_path / "harvest.db")
    harvested = SatNOGSHarvester(db).harvest_payload([observation], norad_id=33591)
    assert harvested["inserted"] == 3
    assert len(db.query_all("SELECT id FROM snr_observations")) == 3
    status_harvested = SatNOGSHarvester(db).harvest_payload([{"id": "status-only", "ground_station": "fixture-station", "start": "2024-01-02T00:00:00Z", "status": "failed"}], norad_id=33591)
    assert status_harvested["inserted"] == 0
    assert len(db.query_all("SELECT id FROM observation_statuses")) == 1


def test_physics_build_manifest_and_capacity_bridge(tmp_path):
    records = build_physics_records(3, seed=11)
    composition_records = build_physics_records(10, seed=11)
    pass_satellites = pd.DataFrame(composition_records).drop_duplicates("pass_id")["satellite_norad"].value_counts().to_dict()
    assert pass_satellites == {33591: 7, 39634: 2, 25544: 1}
    segments = apply_quality_gates(aggregate_segments(records))
    manifest = build_manifest(segments, dataset_id="test-physics", source="physics", raw_timebins=len(records))
    assert manifest["source"] == "physics"
    assert manifest["date_range"][0] is not None
    assert manifest["rows"]["segments"] == len(segments)
    assert manifest["stations"]["min_obs"] == 100

    derived = derive_capacity_dataset(segments)
    assert not derived.empty
    assert (derived["p10_snr_db"] <= derived["p50_snr_db"]).all()
    assert (derived["p50_snr_db"] <= derived["p90_snr_db"]).all()

    d1_path = tmp_path / "d1"
    d1_path.mkdir()
    segments.to_csv(d1_path / "segments.csv", index=False)
    capacity_artifacts = build_capacity(d1_path, tmp_path / "capacity")
    assert Path(capacity_artifacts["data_path"]).exists()
    assert capacity_artifacts["manifest"]["rows"] == len(segments)

    args = SimpleNamespace(
        source="physics", grain="segment", input=None, database=None,
        out=str(tmp_path / "dataset"), dataset_id="cli-physics", satellites=None,
        start=None, end=None, n_passes=2, segment_degrees=5, station_holdout=1,
        seed=11, live=False,
    )
    result = build_dataset(args)
    assert Path(result["data_path"]).exists()
    assert result["manifest"]["dataset_id"] == "cli-physics"
    assert result["manifest"]["date_range"][0] is not None


def test_capacity_bridge_normalizes_numeric_station_ids():
    frame = pd.DataFrame(
        [
            {"row_id": 1, "station_id": 4803, "satellite_norad": 25544, "transmitter_type": "burst", "elevation_bin": 10, "predicted_snr_db": 8.0, "measured_snr_db": 7.0, "residual_db": -1.0, "gate_flags": ""},
            {"row_id": 2, "station_id": 4803, "satellite_norad": 25544, "transmitter_type": "burst", "elevation_bin": 10, "predicted_snr_db": 8.0, "measured_snr_db": 8.0, "residual_db": 0.0, "gate_flags": ""},
        ]
    )
    derived = derive_capacity_dataset(frame)
    assert len(derived) == 2
    assert set(derived["station_id"]) == {"4803"}


def test_scenarios_and_realizations_are_seed_reproducible():
    first = generate_scenario("urgent_injection", seed=42)
    second = generate_scenario("urgent_injection", seed=42)
    assert len(standard_library(42)) == 7
    assert first == second
    assert any(item["priority"] == "critical" for item in first["products"])

    contacts = {
        "c1": {"station_id": "s1", "aos": "2025-01-01T03:00:00+00:00"},
        "c2": {"station_id": "s2", "aos": "2025-01-01T03:30:00+00:00"},
    }
    stations = {"s1": {"lat": 30.0, "lon": 76.0}, "s2": {"lat": 30.4, "lon": 76.3}}
    forecasts = {key: {"p10": 0, "p50": 100, "p90": 200, "p_outage": 0} for key in contacts}
    trace_a = sample_realisation(contacts, forecasts, stations=stations, seed=42)
    trace_b = sample_realisation(contacts, forecasts, stations=stations, seed=42)
    assert dict(trace_a) == dict(trace_b)
    assert trace_a.metadata == trace_b.metadata
    assert len(trace_a.metadata["regional_factors"]) == 1


def test_quantile_training_writes_artifacts_and_zero_baseline_gate(tmp_path):
    records = build_physics_records(3, seed=17)
    frame = apply_quality_gates(aggregate_segments(records))
    input_path = tmp_path / "segments.csv"
    output_dir = tmp_path / "model"
    frame.to_csv(input_path, index=False)
    result = train_dataset(input_path, output_dir, estimators=20, seed=17, station_holdout_count=1)

    assert result["quantiles"] == [0.1, 0.5, 0.9]
    assert result["decision_gate"]["passed"] is False
    assert (output_dir / "metadata.json").exists()
    assert (output_dir / "residual_q10.json").exists()
    bundle = ResidualModelBundle.load(output_dir)
    assert bundle is not None
    predictions = bundle.predict_quantiles(frame.head(2))
    assert list(predictions.columns) == ["p10_residual_db", "p50_residual_db", "p90_residual_db"]
    assert (predictions["p10_residual_db"] <= predictions["p50_residual_db"]).all()

    runtime = create_app(Settings(database_path=str(tmp_path / "runtime.db"), snr_model_dir=str(output_dir), live_weather_enabled=False))
    services = runtime.state.services
    start = utc_now()
    contacts = services.contacts.ensure_horizon(start, start + timedelta(hours=24), ["SENTINEL-1A"], ["patiala"])
    assert contacts
    forecast = services.forecaster.forecast(contacts[0], force_refresh=True)
    assert forecast.snr_source == "d1_quantile_model"
    assert forecast.model_version.startswith("d1-quantile-residual:")
