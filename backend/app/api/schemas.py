"""Pydantic request models for v2 endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from ..config import LinkBudgetConfig


class ProductCreate(BaseModel):
    id: str | None = Field(default=None, min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=240)
    satellite_norad: int = Field(gt=0)
    size_bytes: int = Field(gt=0)
    deadline: datetime
    created_at: datetime | None = None
    priority: Literal["critical", "high", "routine", "bulk"] = "routine"
    required_confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    splittable: bool = True
    progressive: bool = True
    min_useful_fraction: float = Field(default=1.0, ge=0.0, le=1.0)
    eligible_stations: list[str] | None = None

    @field_validator("deadline", "created_at")
    @classmethod
    def normalize_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=240)
    size_bytes: int | None = Field(default=None, gt=0)
    deadline: datetime | None = None
    priority: Literal["critical", "high", "routine", "bulk"] | None = None
    required_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    splittable: bool | None = None
    progressive: bool | None = None
    min_useful_fraction: float | None = Field(default=None, ge=0.0, le=1.0)
    eligible_stations: list[str] | None = None
    state: Literal["waiting", "scheduled", "in_transit", "partial", "delivered", "expired"] | None = None

    @field_validator("deadline")
    @classmethod
    def normalize_deadline(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return value
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class PlanSolveRequest(BaseModel):
    horizon_start: datetime | None = None
    horizon_end: datetime | None = None
    satellite_names: list[str] | None = None
    station_ids: list[str] | None = None
    product_ids: list[str] | None = None
    publish: bool = True
    mode: Literal["p10", "p50"] = "p10"
    force_include: str | None = None


class WhyNotRequest(BaseModel):
    product_id: str


class WhatIfRequest(BaseModel):
    product_id: str | None = None
    priority: Literal["critical", "high", "routine", "bulk"] | None = None
    required_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    deadline: datetime | None = None
    splittable: bool | None = None


class ReplayPassRequest(BaseModel):
    plan_id: str | None = None
    factor: float | None = Field(default=None, ge=0.0, le=2.0)
    outage: bool = False
    scripted_capacity: int | None = Field(default=None, ge=0)
    seed: int = 1337


class ReplayScenarioRequest(BaseModel):
    name: str
    contact_id: str | None = None
    plan_id: str | None = None


class ScenarioGenerateRequest(BaseModel):
    name: str
    seed: int = 1337
    persist: bool = False


class ScenarioLoadRequest(BaseModel):
    seed: int = 1337
    use_live_start: bool = True


class RealisationRequest(BaseModel):
    seed: int = 1337
    correlation: float = Field(default=0.7, ge=0.0, le=0.99)
    plan_id: str | None = None


class HarvestRequest(BaseModel):
    norad_id: int = Field(default=25544, gt=0)
    start: datetime | None = None
    end: datetime | None = None
    limit: int = Field(default=25, ge=1, le=200)
    station_id: str | None = None


class DatasetBuildRequest(BaseModel):
    """Request for an asynchronous D1 segment build."""

    source: Literal["measured", "physics"]
    dataset_id: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    input_path: str | None = None
    n_passes: int = Field(default=100, ge=1, le=5000)
    satellites: list[str] | None = None
    start: datetime | None = None
    end: datetime | None = None
    segment_degrees: int = Field(default=5, ge=1, le=90)
    station_holdout: int = Field(default=5, ge=0, le=100)
    seed: int = Field(default=1337, ge=0)
    live_weather: bool = False
    harvest_before_build: bool = False
    harvest_norad_ids: list[int] | None = None
    harvest_days: int = Field(default=7, ge=1, le=90)
    harvest_limit: int = Field(default=25, ge=1, le=200)
    harvest_station_id: str | None = None


class DatasetCapacityRequest(BaseModel):
    """Request for an asynchronous D2 capacity build from D1 segments."""

    input_dataset_id: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    input_path: str | None = None
    output_dataset_id: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    calibration_dataset_id: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    calibration_path: str | None = None


class DatasetTrainRequest(BaseModel):
    """Request for an asynchronous leakage-safe residual model build."""

    input_dataset_id: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    input_path: str | None = None
    model_id: str | None = Field(default=None, min_length=1, max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    estimators: int = Field(default=250, ge=20, le=2000)
    seed: int = Field(default=1337, ge=0)
    station_holdout: int = Field(default=5, ge=0, le=100)


class DatasetScenarioLibraryRequest(BaseModel):
    """Request to persist the complete standard D3 scenario library."""

    seed: int = Field(default=1337, ge=0)
    library: Literal["standard"] = "standard"
    output_subdir: str = Field(default="scenarios", min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")


class ExplainRequest(BaseModel):
    base_value: float | None = None
    additive_contributions: list[dict[str, Any]] = Field(default_factory=list)
    facts: list[dict[str, Any]] = Field(default_factory=list)


class AnalyzeRequest(LinkBudgetConfig):
    """Alias used by the new /api/analyze adapter."""
