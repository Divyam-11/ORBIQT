"""Validate the hard gates for a historical v2 dataset before promotion."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


REQUIRED_PAIRS = {(25544, "kmitl"), (49387, "miyun")}
REQUIRED_COLUMNS = {
    "pass_id",
    "timestamp",
    "satellite_norad",
    "station_id",
    "tle_epoch",
    "tle_age_hours",
    "weather_source",
    "f107_flux",
    "k_index",
    "space_weather_source",
    "rain_attenuation_db",
    "gas_attenuation_db",
    "ionospheric_loss_db",
    "l_atm_db",
}


def check_dataset(
    dataset_path: str | Path,
    *,
    manifest_path: str | Path | None = None,
    min_passes: int = 800,
    max_tle_age_hours: float = 72.0,
    minimum_f107_sigma: float = 8.4,
) -> dict[str, object]:
    path = Path(dataset_path)
    frame = pd.read_csv(path)
    missing = sorted(REQUIRED_COLUMNS - set(frame.columns))
    if missing:
        raise AssertionError(f"Dataset is missing required columns: {', '.join(missing)}")
    if frame.empty:
        raise AssertionError("Dataset is empty")

    pairs = {(int(norad), str(station)) for norad, station in zip(frame.satellite_norad, frame.station_id)}
    if pairs != REQUIRED_PAIRS:
        raise AssertionError(f"Unexpected satellite/station pairs: {sorted(pairs)}")
    passes = int(frame.pass_id.nunique())
    if passes < min_passes:
        raise AssertionError(f"Only {passes} passes were generated; required at least {min_passes}")
    tle_age_max = float(frame.tle_age_hours.max())
    if tle_age_max > max_tle_age_hours + 1e-9:
        raise AssertionError(f"Maximum TLE age {tle_age_max:.3f} h exceeds {max_tle_age_hours:.3f} h")
    f107_sigma = float(frame.f107_flux.std())
    if f107_sigma <= minimum_f107_sigma:
        raise AssertionError(f"F10.7 sigma {f107_sigma:.3f} does not exceed v1 sigma {minimum_f107_sigma:.3f}")

    weather_sources = {str(value): int(count) for value, count in frame.weather_source.value_counts().items()}
    if any(source == "nominal_fallback" for source in weather_sources):
        raise AssertionError(f"Weather fallback is present: {weather_sources}")
    space_sources = {str(value): int(count) for value, count in frame.space_weather_source.value_counts().items()}
    if any("nominal_fallback" in source for source in space_sources):
        raise AssertionError(f"Space-weather fallback is present: {space_sources}")

    iss = frame[frame.satellite_norad == 25544]
    if iss.empty or float(iss.ionospheric_loss_db.std()) <= 0.0 or float(iss.ionospheric_loss_db.abs().max()) <= 0.0:
        raise AssertionError("ISS ionospheric loss is absent or constant")
    component_error = (
        frame.l_atm_db
        - frame.rain_attenuation_db
        - frame.gas_attenuation_db
        - frame.ionospheric_loss_db
    ).abs()
    if float(component_error.max()) > 1e-8:
        raise AssertionError(f"Atmospheric components do not sum to l_atm_db: max error {component_error.max()}")

    manifest: dict[str, object] = {}
    resolved_manifest_path = Path(manifest_path) if manifest_path is not None else path.with_name("manifest.json")
    if resolved_manifest_path.exists():
        manifest = json.loads(resolved_manifest_path.read_text(encoding="utf-8"))
        if int(manifest.get("rows", -1)) != len(frame) or int(manifest.get("passes", -1)) != passes:
            raise AssertionError("Manifest counts do not match the dataset")

    result: dict[str, object] = {
        "dataset": str(path),
        "rows": len(frame),
        "passes": passes,
        "pairs": [list(pair) for pair in sorted(pairs)],
        "tle_age_hours_max": tle_age_max,
        "f107_sigma": f107_sigma,
        "weather_sources": weather_sources,
        "space_weather_sources": space_sources,
        "iss_ionospheric_loss_db": {
            "min": float(iss.ionospheric_loss_db.min()),
            "max": float(iss.ionospheric_loss_db.max()),
            "std": float(iss.ionospheric_loss_db.std()),
        },
        "status": "pass",
    }
    if manifest:
        result["manifest"] = str(resolved_manifest_path)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="data/datasets/historical_multi_target_v2/historical_training_data.csv")
    parser.add_argument("--manifest")
    parser.add_argument("--min-passes", type=int, default=800)
    parser.add_argument("--max-tle-age-hours", type=float, default=72.0)
    args = parser.parse_args()
    result = check_dataset(
        args.dataset,
        manifest_path=args.manifest,
        min_passes=args.min_passes,
        max_tle_age_hours=args.max_tle_age_hours,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
