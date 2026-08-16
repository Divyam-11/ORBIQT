"""Build D2 capacity quantiles from a D1 segment dataset."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

try:
    from app.ml.capacity_dataset import conformal_p10_correction, derive_capacity_dataset
    from app.ml.dataset import load_dataset
except ModuleNotFoundError:
    from backend.app.ml.capacity_dataset import conformal_p10_correction, derive_capacity_dataset
    from backend.app.ml.dataset import load_dataset


def build_capacity(input_path: str | Path, output_dir: str | Path, calibration_path: str | Path | None = None) -> dict[str, object]:
    source = Path(input_path)
    frame = load_dataset(source)
    calibration = load_dataset(calibration_path) if calibration_path else frame
    correction = conformal_p10_correction(calibration) if calibration_path else 0.0
    capacity = derive_capacity_dataset(frame, conformal_correction_db=correction)
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    csv_path = target / "capacity.csv"
    capacity.to_csv(csv_path, index=False)
    manifest = {
        "dataset_version": "d2-capacity-v1",
        "source_dataset": str(source),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "rows": int(len(capacity)),
        "conformal_p10_correction_db": float(correction),
        "sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
    }
    manifest_path = target / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"output_dir": str(target), "data_path": str(csv_path), "manifest_path": str(manifest_path), "manifest": manifest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="D1 segments.csv or dataset directory")
    parser.add_argument("--out", required=True)
    parser.add_argument("--calibration-input")
    args = parser.parse_args()
    print(json.dumps(build_capacity(args.input, args.out, args.calibration_input), indent=2))


if __name__ == "__main__":
    main()

