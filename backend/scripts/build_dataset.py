"""Build D1 segment datasets.

Examples::

    python -m scripts.build_dataset --source measured --input fixtures/observations.json --out data/datasets/d1_v1
    python -m scripts.build_dataset --source physics --n-passes 500 --out data/datasets/d1_physics_v1

Measured and physics rows are intentionally separate output builds.  The
physics path is a cold-start/smoke-test baseline, never an augmentation of D1.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

import numpy as np
import pandas as pd

try:  # supports ``python -m scripts.build_dataset`` from backend
    from app.config import LinkBudgetConfig, Settings
    from app.db import Database
    from app.ingest.artifacts import extract_observation_artifacts
    from app.ingest.tle import TLEStore
    from app.ml.dataset import aggregate_segments, build_manifest, records_to_frame, write_dataset_artifacts
    from app.ml.gates import apply_quality_gates, gate_breakdown
    from app.ml.labels import LabelJoiner
    from app.ml.splits import make_split_manifest
    from app.ml.weather_history import HistoricalWeatherService
    from app.services.linkbudget import calculate_atmospheric_attenuation, calculate_fspl, calculate_snr
except ModuleNotFoundError:  # supports ``python -m backend.scripts.build_dataset`` from repo root
    from backend.app.config import LinkBudgetConfig, Settings
    from backend.app.db import Database
    from backend.app.ingest.artifacts import extract_observation_artifacts
    from backend.app.ingest.tle import TLEStore
    from backend.app.ml.dataset import aggregate_segments, build_manifest, records_to_frame, write_dataset_artifacts
    from backend.app.ml.gates import apply_quality_gates, gate_breakdown
    from backend.app.ml.labels import LabelJoiner
    from backend.app.ml.splits import make_split_manifest
    from backend.app.ml.weather_history import HistoricalWeatherService
    from backend.app.services.linkbudget import calculate_atmospheric_attenuation, calculate_fspl, calculate_snr


DEFAULT_STATIONS = {
    "patiala": {"id": "patiala", "name": "Patiala", "lat": 30.3398, "lon": 76.3869, "alt": 250.0},
    "bengaluru": {"id": "bengaluru", "name": "Bengaluru", "lat": 12.9716, "lon": 77.5946, "alt": 900.0},
    "hyderabad": {"id": "hyderabad", "name": "Hyderabad", "lat": 17.3850, "lon": 78.4867, "alt": 500.0},
}
SATELLITE_ALIASES = {
    "noaa_apt": 33591,
    "noaa": 33591,
    "iss": 25544,
    "meteor": 39634,
    "sentinel": 39634,
}
DEFAULT_SATELLITE_COMPOSITION = {33591: 0.70, 39634: 0.20, 25544: 0.10}


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _read_input(path: Path) -> list[dict[str, Any]]:
    if path.is_dir():
        files = sorted([*path.glob("*.json"), *path.glob("*.jsonl"), *path.glob("*.csv")])
        records: list[dict[str, Any]] = []
        for item in files:
            records.extend(_read_input(item))
        return records
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path).to_dict("records")
    if path.suffix.lower() == ".jsonl":
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return [dict(item) for item in payload if isinstance(item, Mapping)]
    if isinstance(payload, Mapping):
        for key in ("observations", "records", "samples"):
            if isinstance(payload.get(key), list):
                if key == "samples":
                    return [dict(payload)]
                return [dict(item) for item in payload[key] if isinstance(item, Mapping)]
        return [dict(payload)]
    raise ValueError(f"unsupported dataset input: {path}")


def _database_stations(db: Database) -> dict[str, dict[str, Any]]:
    stations = {key: dict(value) for key, value in DEFAULT_STATIONS.items()}
    try:
        for row in db.query_all("SELECT id,name,lat,lon,alt FROM stations"):
            stations[str(row["id"])] = {"id": str(row["id"]), "name": row["name"], "lat": float(row["lat"]), "lon": float(row["lon"]), "alt": float(row["alt"])}
    except Exception:
        pass
    return stations


def _db_observations(db: Database) -> list[dict[str, Any]]:
    rows = db.query_all("SELECT * FROM snr_observations ORDER BY t,id")
    stations = _database_stations(db)
    result: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["observation_id"] = item.get("satnogs_obs_id") or item.get("id")
        item["station"] = stations.get(str(item.get("station_id")), {"id": item.get("station_id", "unknown")})
        item["frequency_hz"] = item.get("freq_hz")
        item["measured_snr_db"] = item.get("snr_db")
        item["timestamp"] = item.get("t")
        item["extraction_source"] = item.get("extraction_source", "database_observation")
        result.append(item)
    return result


def _station_for(observation: Mapping[str, Any], stations: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    station = observation.get("station")
    if isinstance(station, Mapping):
        result = dict(station)
        result.setdefault("id", str(observation.get("station_id", "unknown")))
        return result
    station_id = str(observation.get("station_id", observation.get("ground_station", "patiala")))
    return dict(stations.get(station_id, {"id": station_id, "lat": 0.0, "lon": 0.0, "alt": 0.0}))


def _samples_for(observation: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = observation.get("samples", observation.get("time_bins"))
    if isinstance(raw, list):
        return [dict(item) for item in raw if isinstance(item, Mapping)]
    if any(key in observation for key in ("snr_db", "measured_snr_db", "signal_db")):
        return [dict(observation)]
    artifact = extract_observation_artifacts(observation)
    return artifact.samples


def build_measured_records(observations: Iterable[Mapping[str, Any]], db: Database, live_weather: bool = False, cache_path: Path | None = None) -> tuple[list[dict[str, Any]], int, dict[str, int]]:
    stations = _database_stations(db)
    tle_store = TLEStore(db)
    weather = HistoricalWeatherService(cache_path=cache_path, enabled=live_weather)
    joiner = LabelJoiner(tle_store=tle_store, weather=weather)
    records: list[dict[str, Any]] = []
    raw_count = 0
    sources: Counter[str] = Counter()
    for observation in observations:
        if str(observation.get("source", "")).lower().startswith("physics"):
            raise ValueError("physics rows cannot be mixed into a measured dataset")
        samples = _samples_for(observation)
        raw_count += len(samples)
        source = str(observation.get("extraction_source", "precomputed"))
        if samples:
            labelled = joiner.build_labeled_records(observation, _station_for(observation, stations), samples)
            records.extend(labelled)
            for item in labelled:
                sources[str(item.get("extraction_source", source))] += 1
        else:
            sources["status_only"] += 1
    return records, raw_count, dict(sources)


def _physics_stations() -> list[dict[str, Any]]:
    return list(DEFAULT_STATIONS.values())


def _satellite_schedule(n_passes: int, satellites: list[int], rng: np.random.Generator) -> list[int]:
    """Create a deterministic pass-level 70/20/10 NOAA/Meteor/ISS mix."""

    unique = list(dict.fromkeys(int(item) for item in satellites))
    if not unique:
        return []
    raw_weights = np.asarray([DEFAULT_SATELLITE_COMPOSITION.get(item, 1.0) for item in unique], dtype=float)
    weights = raw_weights / max(float(raw_weights.sum()), 1e-12)
    target = np.asarray(weights) * max(0, int(n_passes))
    counts = np.floor(target).astype(int)
    remainder = max(0, int(n_passes) - int(counts.sum()))
    if remainder:
        order = sorted(range(len(unique)), key=lambda index: (-(target[index] - counts[index]), index))
        for index in order[:remainder]:
            counts[index] += 1
    schedule = [satellite for satellite, count in zip(unique, counts) for _ in range(int(count))]
    rng.shuffle(schedule)
    return schedule


def build_physics_records(n_passes: int, seed: int = 1337, start: datetime | None = None, satellites: list[int] | None = None) -> list[dict[str, Any]]:
    """Generate an explicit physics-only cold-start baseline.

    Five repeated bins per elevation segment ensure the segment builder and
    gates are exercised.  These rows have residual zero by construction and
    are never labelled as measured observations.
    """

    rng = np.random.default_rng(int(seed))
    start = start or datetime(2025, 1, 1, tzinfo=timezone.utc)
    sats = satellites or [33591, 39634, 25544]
    schedule = _satellite_schedule(n_passes, sats, rng)
    records: list[dict[str, Any]] = []
    for pass_index in range(max(0, int(n_passes))):
        station = _physics_stations()[pass_index % len(_physics_stations())]
        norad = int(schedule[pass_index])
        pass_start = start + timedelta(hours=float(pass_index) * 1.7)
        max_elevation = float(rng.uniform(35.0, 85.0))
        frequency = 145800000.0 if norad == 25544 else 137100000.0
        for elevation_bin in range(5, int(max_elevation) + 1, 5):
            for repeat in range(5):
                elevation = min(max_elevation, elevation_bin + float(rng.uniform(0.05, 4.8)))
                slant_range = 2200.0 - 1300.0 * math.sin(math.radians(min(89.0, elevation)))
                bandwidth = 25000.0 if norad != 39634 else 120000.0
                config = LinkBudgetConfig(lat=station["lat"], lon=station["lon"], elevation_m=station["alt"], freq_ghz=frequency / 1e9, satellite_name=f"NORAD-{norad}")
                fspl = calculate_fspl(slant_range, config.freq_ghz)
                atmosphere = calculate_atmospheric_attenuation(config.lat, config.lon, config.freq_ghz, elevation, 0.0, 50.0)
                predicted = calculate_snr(fspl, atmosphere, config, bandwidth)
                records.append({
                    "pass_id": f"physics-pass-{pass_index:06d}",
                    "observation_id": f"physics-obs-{pass_index:06d}",
                    "station_id": station["id"],
                    "station": station,
                    "satellite_norad": norad,
                    "timestamp": (pass_start + timedelta(seconds=(elevation_bin * 5 + repeat) * 2)).isoformat(),
                    "elevation_deg": elevation,
                    "azimuth_deg": float((elevation_bin * 7 + repeat * 2) % 360),
                    "slant_range_km": slant_range,
                    "range_rate_km_s": 0.0,
                    "frequency_hz": frequency,
                    "bandwidth_hz": bandwidth,
                    "transmitter_type": "burst" if norad == 25544 else ("continuous_digital" if norad == 39634 else "continuous_analogue"),
                    "predicted_snr_db": predicted,
                    "measured_snr_db": predicted,
                    "tle_age_hours": 0.0,
                    "station_obs_count": 100,
                    "quality_flag": "GOOD",
                    "extraction_source": "physics_generator",
                    "carrier_detected": True,
                    "carrier_detect_fraction": 1.0,
                })
    return records


def build_dataset(args: argparse.Namespace) -> dict[str, Any]:
    output = Path(args.out)
    database_path = Path(args.database) if args.database else Path(__file__).resolve().parents[1] / "data" / "orbiqt.db"
    start = _parse_time(args.start)
    end = _parse_time(args.end)
    selected_sats: list[int] | None = None
    if args.satellites:
        selected_sats = []
        for item in args.satellites.split(","):
            value = item.strip().lower()
            selected_sats.append(int(SATELLITE_ALIASES.get(value, value)))
    if args.source == "physics":
        raw_records = build_physics_records(args.n_passes, args.seed, start, selected_sats)
        raw_count = len(raw_records)
        extraction_sources = {"physics_generator": raw_count}
    else:
        db = Database(database_path)
        observations = _read_input(Path(args.input)) if args.input else _db_observations(db)
        if selected_sats:
            observations = [item for item in observations if int(float(item.get("satellite_norad", item.get("norad_id", 0)) or 0)) in selected_sats]
        raw_records, raw_count, extraction_sources = build_measured_records(observations, db, live_weather=args.live, cache_path=output / "weather_cache.json")
    if start or end:
        raw_frame = records_to_frame(raw_records)
        stamp = pd.to_datetime(raw_frame.get("timestamp", pd.Series(dtype=str)), utc=True, errors="coerce")
        mask = pd.Series(True, index=raw_frame.index)
        if start:
            mask &= stamp >= pd.Timestamp(start)
        if end:
            mask &= stamp <= pd.Timestamp(end)
        raw_records = raw_frame.loc[mask].to_dict("records")
    segments = aggregate_segments(raw_records, segment_degrees=args.segment_degrees)
    segments = apply_quality_gates(segments)
    split_manifest = make_split_manifest(segments, n_station_holdout=args.station_holdout, seed=args.seed) if not segments.empty else {}
    manifest = build_manifest(
        segments,
        dataset_id=args.dataset_id or f"d1_{args.source}_v1",
        source=args.source,
        raw_timebins=raw_count,
        date_range=(args.start, args.end) if (args.start or args.end) else None,
        splits=split_manifest,
        gate_breakdown=gate_breakdown(segments),
        extraction_sources=extraction_sources,
        extra={"grain": "segment", "segment_degrees": args.segment_degrees, "physics_rows_are_separate": True, "target_satellite_composition": {str(key): value for key, value in DEFAULT_SATELLITE_COMPOSITION.items()}, "iss_evaluation_holdout": 25544},
    )
    return write_dataset_artifacts(segments, output, manifest)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=("measured", "physics"), required=True)
    parser.add_argument("--grain", choices=("segment",), default="segment")
    parser.add_argument("--input", help="JSON/JSONL/CSV observations; omitted uses snr_observations in SQLite")
    parser.add_argument("--database", help="SQLite path for measured observations")
    parser.add_argument("--out", required=True)
    parser.add_argument("--dataset-id")
    parser.add_argument("--satellites", help="comma-separated NORAD IDs or aliases noaa_apt,meteor,iss")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--n-passes", type=int, default=100)
    parser.add_argument("--segment-degrees", type=int, default=5)
    parser.add_argument("--station-holdout", type=int, default=5)
    parser.add_argument("--seed", type=int, default=1337)
    parser.add_argument("--live", action="store_true", help="fetch and cache Open-Meteo historical weather")
    args = parser.parse_args()
    print(json.dumps(build_dataset(args), indent=2, default=str))


if __name__ == "__main__":
    main()
