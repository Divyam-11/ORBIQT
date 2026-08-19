"""Distil the EuroSAT geographic grid into a compact, self-contained bin pack.

The CPSS environment only ever reads one EuroSAT tile per orbital bin, so the
full 27k-image / 223 MB dataset is unnecessary at serving time. This script
rebuilds the grid with the *same* loader, seed, and bin count used for the
published results and persists only the tiles that the grid actually selects.

Fidelity note: the tile -> bin assignment is produced by the original
``EuroSATGeographicGrid`` implementation, so the served environment observes
exactly the imagery the trained policy was evaluated against.

Usage (inside the conda env that carries torch/torchvision):
    python -m scripts.distil_eurosat_bins --simulation-dir <path> --data-root <path>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = BACKEND_DIR / "data" / "seeds" / "eurosat_bins.npz"
DEFAULT_MISSION_CONFIG = BACKEND_DIR / "data" / "seeds" / "mission_config.yaml"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--simulation-dir",
        required=True,
        help="Directory containing eurosat_loader.py (the research simulation tree).",
    )
    parser.add_argument(
        "--data-root",
        required=True,
        help="Directory containing the downloaded EuroSAT dataset.",
    )
    parser.add_argument("--num-bins", type=int, default=360, help="Angular bins around the orbit.")
    parser.add_argument("--seed", type=int, default=42, help="Grid assignment seed used for the published run.")
    parser.add_argument("--mission-config", default=str(DEFAULT_MISSION_CONFIG))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    simulation_dir = Path(args.simulation_dir).expanduser().resolve()
    if not (simulation_dir / "eurosat_loader.py").is_file():
        raise SystemExit(f"eurosat_loader.py not found under {simulation_dir}")
    sys.path.insert(0, str(simulation_dir))

    from eurosat_loader import EuroSATGeographicGrid  # noqa: E402  (path-dependent import)

    grid = EuroSATGeographicGrid(
        data_root=str(Path(args.data_root).expanduser().resolve()),
        num_bins=args.num_bins,
        mission_config_path=args.mission_config,
        seed=args.seed,
        download=False,
    )

    tiles = np.zeros((args.num_bins, 3, 64, 64), dtype=np.uint8)
    for bin_index, dataset_index in enumerate(grid.grid_indices):
        image, _ = grid.dataset[int(dataset_index)]
        array = image.numpy() if hasattr(image, "numpy") else np.asarray(image, dtype=np.float32)
        tiles[bin_index] = np.clip(np.rint(array * 255.0), 0, 255).astype(np.uint8)

    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        output,
        tiles=tiles,
        classes=np.array(grid.grid_classes, dtype=object),
        voi=np.asarray(grid.grid_voi, dtype=np.float32),
        dataset_indices=np.asarray(grid.grid_indices, dtype=np.int64),
        num_bins=np.int64(args.num_bins),
        seed=np.int64(args.seed),
        mission=np.array(grid.mission_name, dtype=object),
    )

    size_mb = output.stat().st_size / (1024 * 1024)
    print(f"[distil] wrote {output} ({size_mb:.1f} MB) for {args.num_bins} bins")
    print(f"[distil] mission={grid.mission_name} tiles_source={len(grid.dataset)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
