"""Dataset and generated-scenario diagnostics exposed by the backend."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request, status

from ..config import BACKEND_DIR
from ..ml.dataset import SEGMENT_SCHEMA
from ..ml.gates import GateConfig
from ..ml.scenarios import generate_scenario, standard_library, write_scenario
from ..domain.models import Product
from ..utils import parse_datetime, utc_now
from .common import bad_request, not_found, services_from
from .schemas import DatasetBuildRequest, DatasetCapacityRequest, DatasetScenarioLibraryRequest, DatasetTrainRequest, HarvestRequest, ScenarioGenerateRequest, ScenarioLoadRequest


router = APIRouter(prefix="/api", tags=["datasets"])

DATA_ROOT = BACKEND_DIR / "data"
DATASET_ROOT = DATA_ROOT / "datasets"
MODEL_ROOT = DATA_ROOT / "models"


def _safe_identifier(value: str, label: str) -> str:
    if not value or len(value) > 120 or not all(character.isalnum() or character in "._-" for character in value) or not value[0].isalnum():
        raise bad_request(f"{label} must contain only letters, numbers, '.', '_' or '-'.", "INVALID_PATH")
    return value


def _safe_existing_path(value: str, label: str) -> Path:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = BACKEND_DIR / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(BACKEND_DIR.resolve())
    except ValueError as error:
        raise bad_request(f"{label} must stay inside the backend directory.", "INVALID_PATH") from error
    if not resolved.exists():
        raise bad_request(f"{label} does not exist: {value}", "PATH_NOT_FOUND")
    return resolved


def _dataset_input(dataset_id: str | None, input_path: str | None) -> Path:
    if dataset_id and input_path:
        raise bad_request("Provide either input_dataset_id or input_path, not both.", "AMBIGUOUS_INPUT")
    if dataset_id:
        safe_id = _safe_identifier(dataset_id, "input_dataset_id")
        path = DATASET_ROOT / safe_id
        if not path.exists():
            raise bad_request(f"Dataset '{safe_id}' does not exist under backend/data/datasets.", "DATASET_NOT_FOUND")
        return path
    if input_path:
        return _safe_existing_path(input_path, "input_path")
    raise bad_request("An input_dataset_id or input_path is required.", "MISSING_INPUT")


def _output_dataset(dataset_id: str | None, default: str) -> tuple[str, Path]:
    safe_id = _safe_identifier(dataset_id or default, "dataset_id")
    return safe_id, DATASET_ROOT / safe_id


def _request_json(payload: Any) -> dict[str, Any]:
    return payload.model_dump(mode="json")


def _build_d1(payload: DatasetBuildRequest, request: Request) -> dict[str, Any]:
    services = services_from(request)
    dataset_id, output = _output_dataset(payload.dataset_id, f"d1_{payload.source}_v1")
    input_path = _safe_existing_path(payload.input_path, "input_path") if payload.input_path else None
    harvest_result: dict[str, Any] | None = None
    if payload.harvest_before_build:
        if payload.source != "measured":
            raise ValueError("harvest_before_build is only valid for a measured dataset.")
        harvest_end = payload.end or utc_now()
        harvest_start = payload.start or harvest_end - timedelta(days=payload.harvest_days)
        norad_ids = payload.harvest_norad_ids or [25544]
        harvest_runs = [
            services.satnogs.harvest(
                norad_id=norad_id,
                start=harvest_start,
                end=harvest_end,
                limit=payload.harvest_limit,
                station_id=payload.harvest_station_id,
            )
            for norad_id in norad_ids
        ]
        harvest_result = {
            "runs": harvest_runs,
            "processed": sum(int(item.get("processed", 0)) for item in harvest_runs),
            "inserted": sum(int(item.get("inserted", 0)) for item in harvest_runs),
        }
    try:
        from scripts.build_dataset import build_dataset
    except ModuleNotFoundError:
        from backend.scripts.build_dataset import build_dataset
    args = argparse.Namespace(
        source=payload.source,
        grain="segment",
        input=str(input_path) if input_path else None,
        database=services.settings.database_path,
        out=str(output),
        dataset_id=dataset_id,
        satellites=",".join(payload.satellites) if payload.satellites else None,
        start=payload.start.isoformat() if payload.start else None,
        end=payload.end.isoformat() if payload.end else None,
        n_passes=payload.n_passes,
        segment_degrees=payload.segment_degrees,
        station_holdout=payload.station_holdout,
        seed=payload.seed,
        live=payload.live_weather,
    )
    result = build_dataset(args)
    return {"dataset": result, "harvest": harvest_result}


def _build_d2(payload: DatasetCapacityRequest, request: Request) -> dict[str, Any]:
    input_path = _dataset_input(payload.input_dataset_id, payload.input_path)
    input_id = payload.input_dataset_id or input_path.name
    output_id, output = _output_dataset(payload.output_dataset_id, f"d2_{input_id}")
    calibration_path: Path | None = None
    if payload.calibration_dataset_id or payload.calibration_path:
        calibration_path = _dataset_input(payload.calibration_dataset_id, payload.calibration_path)
    try:
        from scripts.build_capacity import build_capacity
    except ModuleNotFoundError:
        from backend.scripts.build_capacity import build_capacity
    result = build_capacity(input_path, output, calibration_path)
    return {"dataset_id": output_id, "capacity": result}


def _build_scenarios(payload: DatasetScenarioLibraryRequest) -> dict[str, Any]:
    try:
        from app.ml.scenarios import standard_library, write_scenario
    except ModuleNotFoundError:
        from backend.app.ml.scenarios import standard_library, write_scenario
    output = DATA_ROOT / payload.output_subdir
    written = [write_scenario(name, output, seed=payload.seed) for name in standard_library(payload.seed)]
    return {"library": payload.library, "seed": payload.seed, "output_dir": str(output), "count": len(written), "files": [item["path"] for item in written]}


def _train_model(payload: DatasetTrainRequest, request: Request) -> dict[str, Any]:
    input_path = _dataset_input(payload.input_dataset_id, payload.input_path)
    input_id = payload.input_dataset_id or input_path.name
    model_id = _safe_identifier(payload.model_id or f"{input_id}_model", "model_id")
    output = MODEL_ROOT / model_id
    try:
        from app.ml.train_snr_residual import train_dataset
    except ModuleNotFoundError:
        from backend.app.ml.train_snr_residual import train_dataset
    result = train_dataset(input_path, output, estimators=payload.estimators, seed=payload.seed, station_holdout_count=payload.station_holdout)
    services_from(request).registry.pin(model_id, "snr_residual", result, str(output))
    return {"model_id": model_id, "model_dir": str(output), "training": result}


@router.get("/dataset-contract")
def dataset_contract() -> dict[str, Any]:
    config = GateConfig()
    return {"dataset_version": "d1-segment-v1", "grain": "5_degree_elevation_segment", "schema": SEGMENT_SCHEMA, "gates": {"min_carrier_snr_db": config.min_carrier_snr_db, "max_noise_std_db": config.max_noise_std_db, "min_elevation_deg": config.min_elevation_deg, "min_samples": config.min_samples, "max_tle_age_days": config.max_tle_age_days, "min_station_observations": config.min_station_observations, "min_carrier_detect_fraction": config.min_carrier_detect_fraction}, "sources": ["measured", "physics"]}


@router.get("/datasets")
def datasets() -> list[dict[str, Any]]:
    root = DATASET_ROOT
    if not root.exists():
        return []
    result: list[dict[str, Any]] = []
    for manifest_path in sorted(root.glob("*/manifest.json")):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                manifest = {"manifest": manifest}
            manifest.setdefault("dataset_id", manifest_path.parent.name)
            manifest.setdefault("path", str(manifest_path.parent))
            result.append(manifest)
        except (OSError, ValueError):
            result.append({"dataset_id": manifest_path.parent.name, "manifest_error": True})
    return result


@router.get("/datasets/jobs")
def dataset_jobs(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> list[dict[str, Any]]:
    """List asynchronous dataset build jobs, newest first."""

    return request.app.state.dataset_jobs.list(limit)


@router.get("/datasets/jobs/{job_id}")
def dataset_job(job_id: str, request: Request) -> dict[str, Any]:
    job = request.app.state.dataset_jobs.get(job_id)
    if job is None:
        raise not_found(f"Dataset job '{job_id}' was not found.", "DATASET_JOB_NOT_FOUND")
    return job


@router.post("/datasets/build", status_code=status.HTTP_202_ACCEPTED)
def build_dataset_api(payload: DatasetBuildRequest, request: Request) -> dict[str, Any]:
    """Submit a D1 measured or physics dataset build and return its job ID."""

    if payload.source == "physics" and payload.input_path:
        raise bad_request("input_path is only valid for a measured dataset.", "INVALID_INPUT")
    if payload.source == "physics" and payload.harvest_before_build:
        raise bad_request("harvest_before_build is only valid for a measured dataset.", "INVALID_INPUT")
    if payload.source == "measured" and payload.harvest_before_build and payload.input_path:
        raise bad_request("harvest_before_build cannot be combined with input_path.", "AMBIGUOUS_INPUT")
    if payload.input_path:
        _safe_existing_path(payload.input_path, "input_path")
    _output_dataset(payload.dataset_id, f"d1_{payload.source}_v1")
    job = request.app.state.dataset_jobs.submit("d1_build", _request_json(payload), lambda: _build_d1(payload, request))
    return {"job": job, "poll": f"/api/datasets/jobs/{job['job_id']}"}


@router.post("/datasets/capacity", status_code=status.HTTP_202_ACCEPTED)
def build_capacity_api(payload: DatasetCapacityRequest, request: Request) -> dict[str, Any]:
    """Submit a D2 capacity-quantile build from a D1 dataset."""

    _dataset_input(payload.input_dataset_id, payload.input_path)
    if payload.calibration_dataset_id or payload.calibration_path:
        _dataset_input(payload.calibration_dataset_id, payload.calibration_path)
    job = request.app.state.dataset_jobs.submit("d2_capacity", _request_json(payload), lambda: _build_d2(payload, request))
    return {"job": job, "poll": f"/api/datasets/jobs/{job['job_id']}"}


@router.post("/datasets/scenarios/build", status_code=status.HTTP_202_ACCEPTED)
def build_scenario_library_api(payload: DatasetScenarioLibraryRequest, request: Request) -> dict[str, Any]:
    """Submit a build of all standard D3 scenario JSON files."""

    job = request.app.state.dataset_jobs.submit("d3_scenarios", _request_json(payload), lambda: _build_scenarios(payload))
    return {"job": job, "poll": f"/api/datasets/jobs/{job['job_id']}"}


@router.post("/datasets/train", status_code=status.HTTP_202_ACCEPTED)
def train_dataset_api(payload: DatasetTrainRequest, request: Request) -> dict[str, Any]:
    """Submit leakage-safe D1 residual quantile model training."""

    _dataset_input(payload.input_dataset_id, payload.input_path)
    job = request.app.state.dataset_jobs.submit("d1_train", _request_json(payload), lambda: _train_model(payload, request))
    return {"job": job, "poll": f"/api/datasets/jobs/{job['job_id']}"}


@router.post("/datasets/harvest")
def harvest_dataset_snr(request: Request, payload: HarvestRequest | None = None) -> dict[str, Any]:
    """Fetch measured SatNOGS observations for a subsequent measured D1 build."""

    payload = payload or HarvestRequest()
    return services_from(request).satnogs.harvest(payload.norad_id, payload.start, payload.end, payload.limit, payload.station_id)


@router.get("/scenarios")
def scenarios(seed: int = Query(default=1337, ge=0)) -> list[dict[str, Any]]:
    return [{"name": name, **{key: value for key, value in asdict(spec).items() if key != "name"}} for name, spec in standard_library(seed).items()]


@router.get("/scenarios/{name}")
def scenario(name: str, seed: int = Query(default=1337, ge=0)) -> dict[str, Any]:
    if name not in standard_library(seed):
        raise not_found(f"Unknown scenario '{name}'.", "SCENARIO_NOT_FOUND")
    return generate_scenario(name, seed=seed)


@router.post("/scenarios/{name}/load")
def load_scenario(name: str, payload: ScenarioLoadRequest, request: Request) -> dict[str, Any]:
    services = request.app.state.services
    if name not in standard_library(payload.seed):
        raise not_found(f"Unknown scenario '{name}'.", "SCENARIO_NOT_FOUND")
    start = utc_now() if payload.use_live_start else None
    generated = generate_scenario(name, seed=payload.seed, start=start)
    loaded: list[str] = []
    for item in generated["products"]:
        product = Product(
            id=str(item["id"]),
            name=str(item["name"]),
            satellite_norad=int(item["satellite_norad"]),
            size_bytes=int(item["size_bytes"]),
            created_at=parse_datetime(item["created_at"]),
            deadline=parse_datetime(item["deadline"]),
            priority=item["priority"],
            required_confidence=float(item["required_confidence"]),
            splittable=bool(item["splittable"]),
            progressive=bool(item["progressive"]),
            min_useful_fraction=float(item["min_useful_fraction"]),
            eligible_stations=item.get("eligible_stations"),
        )
        services.products.save(product)
        loaded.append(product.id)
    return {"scenario": name, "seed": payload.seed, "product_count": len(loaded), "product_ids": loaded, "start": generated["start"], "events": generated["events"]}


@router.post("/scenarios/generate")
def generate(payload: ScenarioGenerateRequest) -> dict[str, Any]:
    if payload.name not in standard_library(payload.seed):
        raise not_found(f"Unknown scenario '{payload.name}'.", "SCENARIO_NOT_FOUND")
    if payload.persist:
        result = write_scenario(payload.name, BACKEND_DIR / "data" / "scenarios", seed=payload.seed)
        return result["scenario"] | {"path": result["path"]}
    return generate_scenario(payload.name, seed=payload.seed)
