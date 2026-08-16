"""Generate the committed standard D3 scenario library."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from app.ml.scenarios import standard_library, write_scenario
except ModuleNotFoundError:
    from backend.app.ml.scenarios import standard_library, write_scenario


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", choices=("standard",), default="standard")
    parser.add_argument("--out", default="data/scenarios")
    parser.add_argument("--seed", type=int, default=1337)
    args = parser.parse_args()
    target = Path(args.out)
    target.mkdir(parents=True, exist_ok=True)
    written = [write_scenario(name, target, seed=args.seed) for name in standard_library(args.seed)]
    print(json.dumps({"library": args.library, "count": len(written), "files": [item["path"] for item in written]}, indent=2))


if __name__ == "__main__":
    main()

