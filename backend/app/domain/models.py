"""Pure domain objects used by the planner and reliability evaluator.

These classes intentionally contain no database, web, Skyfield, or ML imports.
They are small dataclasses so the solver can be tested independently of FastAPI.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Literal


Priority = Literal["critical", "high", "routine", "bulk"]
ProductState = Literal["waiting", "scheduled", "in_transit", "partial", "delivered", "expired"]
AllocationRole = Literal["primary", "backup"]
SnrSource = Literal["measured_calibrated", "physics_only", "d1_quantile_model"]


@dataclass(frozen=True)
class GeometrySample:
    timestamp: datetime
    elevation_deg: float
    azimuth_deg: float
    slant_range_km: float
    range_rate_km_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "elevation_deg": self.elevation_deg,
            "azimuth_deg": self.azimuth_deg,
            "slant_range_km": self.slant_range_km,
            "range_rate_km_s": self.range_rate_km_s,
        }


@dataclass
class CapacityForecast:
    contact_id: str
    p10_bytes: int
    p50_bytes: int
    p90_bytes: int
    outage_probability: float
    model_version: str
    issued_at: datetime
    snr_source: SnrSource = "physics_only"
    drivers: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.p10_bytes = max(0, int(self.p10_bytes))
        self.p50_bytes = max(self.p10_bytes, int(self.p50_bytes))
        self.p90_bytes = max(self.p50_bytes, int(self.p90_bytes))
        self.outage_probability = min(1.0, max(0.0, float(self.outage_probability)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "contact_id": self.contact_id,
            "p10_bytes": self.p10_bytes,
            "p50_bytes": self.p50_bytes,
            "p90_bytes": self.p90_bytes,
            "outage_probability": self.outage_probability,
            "model_version": self.model_version,
            "issued_at": self.issued_at.isoformat(),
            "snr_source": self.snr_source,
            "drivers": self.drivers,
        }


@dataclass
class Contact:
    id: str
    satellite_norad: int
    station_id: str
    aos: datetime
    los: datetime
    max_elevation_deg: float
    profile: list[GeometrySample]
    nominal_capacity_bytes: int
    forecast: CapacityForecast | None = None
    tle_snapshot_id: int | None = None

    @property
    def duration_seconds(self) -> float:
        return max(0.0, (self.los - self.aos).total_seconds())

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "satellite_norad": self.satellite_norad,
            "station_id": self.station_id,
            "aos": self.aos.isoformat(),
            "los": self.los.isoformat(),
            "max_elevation_deg": self.max_elevation_deg,
            "profile": [sample.to_dict() for sample in self.profile],
            "nominal_capacity_bytes": self.nominal_capacity_bytes,
            "forecast": self.forecast.to_dict() if self.forecast else None,
            "tle_snapshot_id": self.tle_snapshot_id,
        }


@dataclass
class Product:
    id: str
    name: str
    satellite_norad: int
    size_bytes: int
    created_at: datetime
    deadline: datetime
    priority: Priority = "routine"
    required_confidence: float = 0.95
    splittable: bool = True
    progressive: bool = True
    min_useful_fraction: float = 1.0
    eligible_stations: list[str] | None = None
    state: ProductState = "waiting"
    delivered_bytes: int = 0

    def __post_init__(self) -> None:
        self.size_bytes = max(1, int(self.size_bytes))
        self.delivered_bytes = min(self.size_bytes, max(0, int(self.delivered_bytes)))
        self.required_confidence = min(1.0, max(0.0, float(self.required_confidence)))
        self.min_useful_fraction = min(1.0, max(0.0, float(self.min_useful_fraction)))

    @property
    def remaining_bytes(self) -> int:
        return max(0, self.size_bytes - self.delivered_bytes)

    @property
    def useful_bytes(self) -> int:
        return int(round(self.size_bytes * self.min_useful_fraction))

    def to_dict(self) -> dict[str, Any]:
        result = asdict(self)
        result["created_at"] = self.created_at.isoformat()
        result["deadline"] = self.deadline.isoformat()
        return result


@dataclass
class Allocation:
    plan_id: str
    product_id: str
    contact_id: str
    committed_bytes: int
    flex_bytes: int
    role: AllocationRole = "primary"
    order_index: int = 0

    @property
    def total_bytes(self) -> int:
        return max(0, int(self.committed_bytes)) + max(0, int(self.flex_bytes))

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "product_id": self.product_id,
            "contact_id": self.contact_id,
            "committed_bytes": int(self.committed_bytes),
            "flex_bytes": int(self.flex_bytes),
            "role": self.role,
            "order_index": int(self.order_index),
            "total_bytes": self.total_bytes,
        }


@dataclass
class Commitment:
    id: str
    product_id: str
    plan_id: str
    promised_by: datetime
    promised_confidence: float
    current_confidence: float
    contact_chain: list[dict[str, Any]]
    status: Literal["open", "met", "missed", "revised", "released"] = "open"
    prev_hash: str = ""
    event_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "product_id": self.product_id,
            "plan_id": self.plan_id,
            "promised_by": self.promised_by.isoformat(),
            "promised_confidence": self.promised_confidence,
            "current_confidence": self.current_confidence,
            "contact_chain": self.contact_chain,
            "status": self.status,
            "prev_hash": self.prev_hash,
            "hash": self.event_hash,
        }


@dataclass
class Plan:
    id: str
    created_at: datetime
    horizon_start: datetime
    horizon_end: datetime
    objective_value: float
    solver_status: str
    allocations: list[Allocation] = field(default_factory=list)
    confidence: dict[str, float] = field(default_factory=dict)
    certificate: dict[str, Any] = field(default_factory=dict)
    explanations: list[dict[str, Any]] = field(default_factory=list)

    def allocations_for(self, product_id: str, role: AllocationRole | None = None) -> list[Allocation]:
        return [
            item
            for item in self.allocations
            if item.product_id == product_id and (role is None or item.role == role)
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.id,
            "id": self.id,
            "created_at": self.created_at.isoformat(),
            "horizon_start": self.horizon_start.isoformat(),
            "horizon_end": self.horizon_end.isoformat(),
            "objective_value": self.objective_value,
            "solver_status": self.solver_status,
            "allocations": [item.to_dict() for item in self.allocations],
            "confidence": self.confidence,
            "certificate": self.certificate,
            "explanations": self.explanations,
        }


@dataclass(frozen=True)
class SNRObservation:
    norad_id: int
    station_id: str
    timestamp: datetime
    signal_db: float
    noise_floor_db: float
    snr_db: float
    frequency_hz: float
    elevation_deg: float
    azimuth_deg: float
    quality: str
    observation_id: int | str | None = None
    source: str = "SatNOGS observation"

    def to_dict(self) -> dict[str, Any]:
        return {
            "norad_id": self.norad_id,
            "station_id": self.station_id,
            "timestamp": self.timestamp.isoformat(),
            "signal_db": self.signal_db,
            "noise_floor_db": self.noise_floor_db,
            "snr_db": self.snr_db,
            "frequency_hz": self.frequency_hz,
            "frequency_mhz": self.frequency_hz / 1e6,
            "elevation_deg": self.elevation_deg,
            "azimuth_deg": self.azimuth_deg,
            "quality": self.quality,
            "observation_id": self.observation_id,
            "source": self.source,
        }
