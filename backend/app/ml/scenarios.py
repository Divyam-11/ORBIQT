"""Seeded mission scenario library (D3)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Mapping

import numpy as np


WeatherRegime = Literal["clear", "mixed", "monsoon"]


@dataclass(frozen=True)
class Event:
    at_hour: float
    kind: str
    station_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ScenarioSpec:
    name: str
    seed: int = 1337
    duration_hours: int = 24
    satellites: list[int] = field(default_factory=lambda: [39634, 33591, 25544])
    stations: list[str] = field(default_factory=lambda: ["patiala", "bengaluru", "hyderabad"])
    arrival_rate_per_hour: dict[str, float] = field(default_factory=lambda: {"image": 1.0, "telemetry": 0.8, "bulk": 0.35})
    size_distribution: dict[str, tuple[float, float]] = field(default_factory=lambda: {"image": (21.0, 0.7), "telemetry": (17.0, 0.45), "bulk": (23.0, 0.8)})
    deadline_offset_hours: dict[str, tuple[float, float]] = field(default_factory=lambda: {"critical": (1.0, 3.0), "high": (3.0, 8.0), "routine": (8.0, 18.0), "bulk": (12.0, 24.0)})
    priority_mix: dict[str, float] = field(default_factory=lambda: {"critical": 0.1, "high": 0.25, "routine": 0.5, "bulk": 0.15})
    weather_regime: WeatherRegime = "mixed"
    injected_events: list[Event] = field(default_factory=list)


def _normalised_mix(values: Mapping[str, float]) -> tuple[list[str], np.ndarray]:
    keys = list(values) or ["routine"]
    weights = np.asarray([max(0.0, float(values[key])) for key in keys], dtype=float)
    if float(weights.sum()) <= 0:
        weights = np.ones(len(keys), dtype=float)
    return keys, weights / weights.sum()


def standard_library(seed: int = 1337) -> dict[str, ScenarioSpec]:
    common = ScenarioSpec(name="nominal_day", seed=seed)
    specs = {
        "nominal_day": common,
        "contention_day": ScenarioSpec(name="contention_day", seed=seed, arrival_rate_per_hour={"image": 1.6, "telemetry": 1.1, "bulk": 0.7}),
        "monsoon_day": ScenarioSpec(name="monsoon_day", seed=seed, weather_regime="monsoon", arrival_rate_per_hour={"image": 1.1, "telemetry": 0.9, "bulk": 0.45}, injected_events=[Event(6.0, "weather_regime", payload={"regime": "monsoon", "capacity_factor": 0.72})]),
        "station_outage": ScenarioSpec(name="station_outage", seed=seed, injected_events=[Event(10.0, "station_outage", station_id="patiala", payload={"duration_hours": 8})]),
        "urgent_injection": ScenarioSpec(name="urgent_injection", seed=seed, injected_events=[Event(9.0, "urgent_product", payload={"deadline_minutes": 90, "size_bytes": 12_000_000})]),
        "deadline_cliff": ScenarioSpec(name="deadline_cliff", seed=seed, arrival_rate_per_hour={"image": 0.0, "telemetry": 0.0, "bulk": 0.0}, injected_events=[Event(3.0, "deadline_cliff", payload={"count": 6, "deadline_offset_hours": 4})]),
        "degraded_forecast": ScenarioSpec(name="degraded_forecast", seed=seed, injected_events=[Event(0.0, "forecast_bias", payload={"capacity_factor": 0.7})]),
    }
    return {name: (spec if spec.name else ScenarioSpec(**{**asdict(spec), "name": name})) for name, spec in specs.items()}


def _spec_with_name(spec: ScenarioSpec, name: str) -> ScenarioSpec:
    if spec.name == name:
        return spec
    values = asdict(spec)
    values["name"] = name
    values["injected_events"] = [Event(**event) if isinstance(event, dict) else event for event in values.get("injected_events", [])]
    return ScenarioSpec(**values)


def _event_payload(event: Event) -> dict[str, Any]:
    return {"at_hour": event.at_hour, "kind": event.kind, "station_id": event.station_id, "payload": event.payload}


def generate_scenario(name: str, seed: int | None = None, spec: ScenarioSpec | None = None, start: datetime | None = None) -> dict[str, Any]:
    effective_seed = int(seed) if seed is not None else 1337
    library = standard_library(effective_seed)
    selected = _spec_with_name(spec or library.get(name, ScenarioSpec(name=name, seed=effective_seed)), name)
    if seed is not None:
        selected = ScenarioSpec(**{**asdict(selected), "seed": int(seed), "injected_events": list(selected.injected_events)})
    rng = np.random.default_rng(selected.seed)
    # Fixed default epoch makes a named scenario a reproducible fixture.  A
    # caller that wants a live mission horizon can pass an explicit start.
    start_time = (start or datetime(2025, 1, 1, tzinfo=timezone.utc)).replace(second=0, microsecond=0)
    priority_keys, priority_weights = _normalised_mix(selected.priority_mix)
    products: list[dict[str, Any]] = []
    counter = 0
    for instrument, rate in selected.arrival_rate_per_hour.items():
        count = int(rng.poisson(max(0.0, float(rate)) * max(0, selected.duration_hours)))
        mu, sigma = selected.size_distribution.get(instrument, (20.0, 0.6))
        for _ in range(count):
            created_offset = float(rng.uniform(0.0, max(1, selected.duration_hours)))
            created = start_time + timedelta(hours=created_offset)
            priority = str(rng.choice(priority_keys, p=priority_weights))
            minimum, maximum = selected.deadline_offset_hours.get(priority, (8.0, 18.0))
            deadline = created + timedelta(hours=float(rng.uniform(minimum, maximum)))
            counter += 1
            satellite = int(rng.choice(selected.satellites))
            size = max(1, int(round(float(rng.lognormal(float(mu), float(sigma))))))
            products.append({
                "id": f"SCN-{selected.name}-{counter:04d}",
                "name": f"{instrument} scenario product {counter}",
                "satellite_norad": satellite,
                "size_bytes": size,
                "created_at": created.isoformat(),
                "deadline": deadline.isoformat(),
                "priority": priority,
                "required_confidence": 0.99 if priority == "critical" else (0.95 if priority == "high" else 0.9),
                "splittable": priority != "critical",
                "progressive": priority in {"routine", "bulk"},
                "min_useful_fraction": 1.0 if priority in {"critical", "high"} else 0.5,
                "eligible_stations": list(selected.stations),
                "state": "waiting",
                "delivered_bytes": 0,
                "instrument_type": instrument,
            })

    for event in selected.injected_events:
        if event.kind == "urgent_product":
            created = start_time + timedelta(hours=float(event.at_hour))
            deadline = created + timedelta(minutes=float(event.payload.get("deadline_minutes", 90)))
            counter += 1
            products.append({
                "id": f"SCN-{selected.name}-URGENT-{counter:04d}",
                "name": "urgent injected product",
                "satellite_norad": int(event.payload.get("satellite_norad", selected.satellites[0])),
                "size_bytes": int(event.payload.get("size_bytes", 12_000_000)),
                "created_at": created.isoformat(),
                "deadline": deadline.isoformat(),
                "priority": "critical",
                "required_confidence": 0.99,
                "splittable": False,
                "progressive": False,
                "min_useful_fraction": 1.0,
                "eligible_stations": list(selected.stations),
                "state": "waiting",
                "delivered_bytes": 0,
                "instrument_type": "urgent",
            })
        elif event.kind == "deadline_cliff":
            count = int(event.payload.get("count", 6))
            deadline = start_time + timedelta(hours=float(event.at_hour) + float(event.payload.get("deadline_offset_hours", 4)))
            for cliff_index in range(count):
                counter += 1
                products.append({
                    "id": f"SCN-{selected.name}-CLIFF-{cliff_index + 1:02d}",
                    "name": f"deadline cliff product {cliff_index + 1}",
                    "satellite_norad": int(selected.satellites[cliff_index % len(selected.satellites)]),
                    "size_bytes": 18_000_000 + cliff_index * 500_000,
                    "created_at": (start_time + timedelta(hours=float(event.at_hour))).isoformat(),
                    "deadline": deadline.isoformat(),
                    "priority": "high" if cliff_index < 2 else "routine",
                    "required_confidence": 0.95,
                    "splittable": True,
                    "progressive": True,
                    "min_useful_fraction": 0.75,
                    "eligible_stations": list(selected.stations),
                    "state": "waiting",
                    "delivered_bytes": 0,
                    "instrument_type": "cliff",
                })
    products.sort(key=lambda item: (item["created_at"], item["id"]))
    return {
        "dataset_id": f"d3_{selected.name}_v1",
        "scenario": selected.name,
        "seed": int(selected.seed),
        # Keep generated JSON byte-stable for a given name/seed/start.  The
        # build epoch is represented by the deterministic scenario start; a
        # caller needing a live horizon can pass an explicit current start.
        "generated_at": start_time.isoformat(),
        "start": start_time.isoformat(),
        "duration_hours": int(selected.duration_hours),
        "weather_regime": selected.weather_regime,
        "satellites": list(selected.satellites),
        "stations": list(selected.stations),
        "events": [_event_payload(event) for event in selected.injected_events],
        "products": products,
        "spec": {
            "arrival_rate_per_hour": selected.arrival_rate_per_hour,
            "size_distribution": {key: list(value) for key, value in selected.size_distribution.items()},
            "deadline_offset_hours": {key: list(value) for key, value in selected.deadline_offset_hours.items()},
            "priority_mix": selected.priority_mix,
        },
    }


def write_scenario(name: str, output_dir: str | Path, seed: int = 1337, start: datetime | None = None) -> dict[str, Any]:
    payload = generate_scenario(name, seed=seed, start=start)
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"{name}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return {"path": str(path), "scenario": payload}


def write_standard_library(output_dir: str | Path, seed: int = 1337, start: datetime | None = None) -> list[dict[str, Any]]:
    return [write_scenario(name, output_dir, seed=seed, start=start) for name in standard_library(seed)]
