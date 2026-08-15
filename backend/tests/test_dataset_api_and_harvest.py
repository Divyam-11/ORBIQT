from __future__ import annotations

import time
from datetime import datetime, timezone
from io import BytesIO

import numpy as np
from PIL import Image
from starlette.requests import Request

from app.api import datasets as datasets_api
from app.api.schemas import DatasetBuildRequest, DatasetCapacityRequest, DatasetScenarioLibraryRequest, DatasetTrainRequest
from app.config import Settings
from app.ingest.artifacts import extract_observation_artifacts
from app.ingest.satnogs import SatNOGSHarvester
from app.main import create_app
from app.db import Database


class _Response:
    def __init__(self, payload=None, content: bytes = b""):
        self._payload = payload
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _request(app, path: str = "/api/datasets/build") -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": path,
            "headers": [],
            "query_string": b"",
            "app": app,
        }
    )


def _wait_for_job(app, job_id: str):
    for _ in range(200):
        job = app.state.dataset_jobs.get(job_id)
        if job and job["status"] in {"succeeded", "failed"}:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def test_harvest_uses_non_empty_default_window_and_correct_filter(monkeypatch, tmp_path):
    db = Database(tmp_path / "harvest.db")
    harvester = SatNOGSHarvester(db)
    calls = []
    observation_time = datetime.now(timezone.utc).isoformat()

    def fake_get(url, params, timeout):
        calls.append((url, params, timeout))
        return _Response(
            [
                {
                    "id": 123,
                    "ground_station": "fixture-station",
                    "start": observation_time,
                    "observation_frequency": 437825000,
                    "snr_db": 11.5,
                    "status": "good",
                }
            ]
        )

    monkeypatch.setattr("app.ingest.satnogs.requests.get", fake_get)
    result = harvester.harvest(norad_id=25544, limit=1)

    assert result["inserted"] == 1
    assert calls[0][1]["norad_cat_id"] == 25544
    assert "satellite__norad_cat_id" not in calls[0][1]
    assert calls[0][1]["start"] < calls[0][1]["end"]
    row = db.query_one("SELECT freq_hz FROM snr_observations LIMIT 1")
    assert row is not None
    assert row["freq_hz"] == 437825000


def test_real_waterfall_key_routes_to_png_parser():
    image = Image.fromarray(np.tile(np.arange(32, dtype=np.uint8), (32, 1)), mode="L")
    stream = BytesIO()
    image.save(stream, format="PNG")
    fetched = []

    def fetcher(url, **kwargs):
        fetched.append((url, kwargs))
        return _Response(content=stream.getvalue())

    result = extract_observation_artifacts({"id": 42, "waterfall": "https://example.test/42.png"}, fetcher=fetcher)

    assert result.extraction_source == "waterfall_png"
    assert result.samples
    assert fetched[0][0].endswith("42.png")


def test_dataset_build_and_capacity_are_reachable_over_api(monkeypatch, tmp_path):
    data_root = tmp_path / "data"
    dataset_root = data_root / "datasets"
    monkeypatch.setattr(datasets_api, "DATA_ROOT", data_root)
    monkeypatch.setattr(datasets_api, "DATASET_ROOT", dataset_root)
    monkeypatch.setattr(datasets_api, "MODEL_ROOT", data_root / "models")
    app = create_app(Settings(database_path=str(tmp_path / "orbiqt.db"), live_weather_enabled=False, monte_carlo_trials=100))
    try:
        response = datasets_api.build_dataset_api(
            DatasetBuildRequest(source="physics", dataset_id="api_physics", n_passes=2, seed=7),
            _request(app),
        )
        job = _wait_for_job(app, response["job"]["job_id"])
        assert job["status"] == "succeeded", job
        assert (dataset_root / "api_physics" / "manifest.json").exists()

        capacity_response = datasets_api.build_capacity_api(
            DatasetCapacityRequest(input_dataset_id="api_physics", output_dataset_id="api_capacity"),
            _request(app, "/api/datasets/capacity"),
        )
        capacity_job = _wait_for_job(app, capacity_response["job"]["job_id"])
        assert capacity_job["status"] == "succeeded", capacity_job
        assert (dataset_root / "api_capacity" / "manifest.json").exists()
        listed = datasets_api.datasets()
        assert {item["dataset_id"] for item in listed} == {"api_physics", "api_capacity"}

        scenario_response = datasets_api.build_scenario_library_api(
            DatasetScenarioLibraryRequest(output_subdir="scenarios-api", seed=7),
            _request(app, "/api/datasets/scenarios/build"),
        )
        scenario_job = _wait_for_job(app, scenario_response["job"]["job_id"])
        assert scenario_job["status"] == "succeeded", scenario_job
        assert scenario_job["result"]["count"] >= 1

        train_response = datasets_api.train_dataset_api(
            DatasetTrainRequest(input_dataset_id="api_physics", model_id="api_model", estimators=20, seed=7),
            _request(app, "/api/datasets/train"),
        )
        train_job = _wait_for_job(app, train_response["job"]["job_id"])
        assert train_job["status"] == "succeeded", train_job
        assert (data_root / "models" / "api_model" / "metadata.json").exists()
    finally:
        app.state.dataset_jobs.shutdown()
