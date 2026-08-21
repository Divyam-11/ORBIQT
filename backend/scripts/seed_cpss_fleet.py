"""Build the CPSS operator-profile seed from live Celestrak elements.

The CPSS page reports scheduling results for the satellites attached to an
operator profile rather than for anonymous simulation agents. This script
resolves a roster of real Earth-observation spacecraft against Celestrak and
writes a seed document containing the profile, its ground station, and a TLE
snapshot per satellite.

The written snapshot doubles as the offline fallback: the application seeds
from this file, and refreshes elements from Celestrak when the network allows.

Usage (inside the conda env that carries skyfield):
    python -m scripts.seed_cpss_fleet
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = BACKEND_DIR / "data" / "seeds" / "cpss_fleet.json"

CELESTRAK_GP_URL = "https://celestrak.org/NORAD/elements/gp.php"

# Roster of sun-synchronous Earth-observation spacecraft. The CPSS policy was
# trained on a Walker-Delta constellation of optical imagers at ~500 km / 97.5
# inclination; these are the closest real analogues, and the Sentinel-2 family
# is the actual source of the EuroSAT imagery used for value-of-information.
DEFAULT_ROSTER: list[dict[str, str]] = [
    {"name": "SENTINEL-2A", "instrument": "MSI multispectral", "role": "primary-imager"},
    {"name": "SENTINEL-2B", "instrument": "MSI multispectral", "role": "primary-imager"},
    {"name": "SENTINEL-2C", "instrument": "MSI multispectral", "role": "primary-imager"},
    {"name": "LANDSAT 8", "instrument": "OLI/TIRS", "role": "primary-imager"},
    {"name": "LANDSAT 9", "instrument": "OLI-2/TIRS-2", "role": "primary-imager"},
    {"name": "SENTINEL-1A", "instrument": "C-band SAR", "role": "all-weather"},
    {"name": "SENTINEL-3A", "instrument": "OLCI/SLSTR", "role": "wide-swath"},
    {"name": "SENTINEL-3B", "instrument": "OLCI/SLSTR", "role": "wide-swath"},
    {"name": "TERRA", "instrument": "MODIS/ASTER", "role": "wide-swath"},
    {"name": "AQUA", "instrument": "MODIS/AIRS", "role": "wide-swath"},
]

# Celestrak groups searched, in order, when resolving roster names.
DEFAULT_GROUPS = ("resource", "active")

# Ground segment. The corrected operating point was trained against three
# stations, and how many there are is not cosmetic: a satellite talks to
# whichever is best placed, and the stations reconcile their delivery ledgers
# only after a terrestrial backhaul delay, so the segment decides what the
# fleet knows and when. The first entry is the operator's own site; the other
# two are the standard polar and southern stations a sun-synchronous fleet
# would actually book.
DEFAULT_STATIONS: list[dict[str, object]] = [
    {"name": "Patiala Ground Station", "lat": 30.3398, "lon": 76.3869, "elevation_m": 250.0},
    {"name": "Svalbard (SvalSat)", "lat": 78.2297, "lon": 15.3975, "elevation_m": 458.0},
    {"name": "Punta Arenas", "lat": -52.9351, "lon": -70.8586, "elevation_m": 35.0},
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--profile-id", default="orbiqt-eo-fleet")
    parser.add_argument("--profile-name", default="Earth Observation Fleet")
    parser.add_argument("--operator", default="ORBIQT Mission Operations")
    parser.add_argument("--station-name", default="Patiala Ground Station")
    parser.add_argument("--station-lat", type=float, default=30.3398)
    parser.add_argument("--station-lon", type=float, default=76.3869)
    parser.add_argument("--station-elevation-m", type=float, default=250.0)
    parser.add_argument(
        "--stations",
        default="",
        help="Ground segment as name:lat:lon:elevation_m entries, comma separated. "
             "Defaults to the three-station segment the policy was trained against.",
    )
    parser.add_argument("--groups", default=",".join(DEFAULT_GROUPS))
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser.parse_args()


def fetch_group(group: str, timeout: float) -> dict[str, tuple[str, str]]:
    """Return {satellite_name: (line1, line2)} for one Celestrak group."""
    response = requests.get(
        CELESTRAK_GP_URL,
        params={"GROUP": group, "FORMAT": "tle"},
        timeout=timeout,
        headers={"User-Agent": "orbiqt-cpss-seed/1.0"},
    )
    response.raise_for_status()
    lines = [line.rstrip() for line in response.text.splitlines() if line.strip()]
    catalogue: dict[str, tuple[str, str]] = {}
    for index in range(0, len(lines) - 2, 3):
        name, line1, line2 = lines[index].strip(), lines[index + 1], lines[index + 2]
        if line1.startswith("1 ") and line2.startswith("2 "):
            catalogue[name.upper()] = (line1, line2)
    return catalogue


def resolve_name(catalogue: dict[str, tuple[str, str]], wanted: str) -> str | None:
    """Match a roster name against catalogue keys, allowing bracketed suffixes."""
    target = wanted.upper()
    if target in catalogue:
        return target
    for key in catalogue:
        base = key.split("(")[0].strip()
        if base == target:
            return key
    return None


def norad_from_line1(line1: str) -> int:
    return int(line1[2:7])


def parse_stations(raw: str) -> list[dict[str, object]]:
    """Ground segment from the CLI, or the trained default when unspecified."""
    if not raw.strip():
        return [dict(station) for station in DEFAULT_STATIONS]
    stations: list[dict[str, object]] = []
    for chunk in raw.split(","):
        parts = [piece.strip() for piece in chunk.split(":")]
        if len(parts) < 3 or not parts[0]:
            raise SystemExit(f"[seed] malformed station '{chunk}'; want name:lat:lon[:elevation_m]")
        stations.append(
            {
                "name": parts[0],
                "lat": float(parts[1]),
                "lon": float(parts[2]),
                "elevation_m": float(parts[3]) if len(parts) > 3 and parts[3] else 0.0,
            }
        )
    return stations


def main() -> int:
    args = parse_args()
    groups = [group.strip() for group in args.groups.split(",") if group.strip()]
    stations = parse_stations(args.stations)

    catalogue: dict[str, tuple[str, str]] = {}
    for group in groups:
        try:
            fetched = fetch_group(group, args.timeout)
        except requests.RequestException as error:
            print(f"[seed] group '{group}' unavailable: {error}")
            continue
        print(f"[seed] group '{group}': {len(fetched)} objects")
        for key, value in fetched.items():
            catalogue.setdefault(key, value)

    if not catalogue:
        raise SystemExit("[seed] no Celestrak elements could be fetched; refusing to write a seed")

    satellites: list[dict[str, object]] = []
    missing: list[str] = []
    for entry in DEFAULT_ROSTER:
        key = resolve_name(catalogue, entry["name"])
        if key is None:
            missing.append(entry["name"])
            continue
        line1, line2 = catalogue[key]
        satellites.append(
            {
                "name": key,
                "norad_id": norad_from_line1(line1),
                "instrument": entry["instrument"],
                "role": entry["role"],
                "line1": line1,
                "line2": line2,
            }
        )

    if missing:
        print(f"[seed] unresolved roster entries: {', '.join(missing)}")
    if not satellites:
        raise SystemExit("[seed] no roster entries resolved; refusing to write a seed")

    document = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": CELESTRAK_GP_URL,
        "groups": groups,
        "profile": {
            "id": args.profile_id,
            "name": args.profile_name,
            "operator": args.operator,
            "station_name": args.station_name,
            "station_lat": args.station_lat,
            "station_lon": args.station_lon,
            "station_elevation_m": args.station_elevation_m,
        },
        "stations": stations,
        "satellites": satellites,
    }

    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    print(f"[seed] wrote {output} with {len(satellites)} satellites "
          f"and {len(stations)} ground stations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
