"""Non-destructive deployment preflight for the packaged OrbiQT serving assets."""

from __future__ import annotations

import argparse
import csv
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.services.catalog import CatalogService  # noqa: E402
from app.services.ranker import FEATURES, PairwiseRanker  # noqa: E402


EXPECTED_MISSION_PAIRS = {"25544": "kmitl", "49387": "miyun"}
HISTORICAL_REQUIRED_COLUMNS = {
    *FEATURES,
    "pass_id",
    "timestamp",
    "snr_db",
}


class Preflight:
    def __init__(self) -> None:
        self.errors = 0
        self.warnings = 0

    def report(self, level: str, message: str) -> None:
        print(f"{level}: {message}")
        if level == "FAIL":
            self.errors += 1
        elif level == "WARN":
            self.warnings += 1


def _nearest_existing_directory(path: Path) -> Path | None:
    candidate = path
    while not candidate.exists() and candidate != candidate.parent:
        candidate = candidate.parent
    if candidate.exists() and candidate.is_dir():
        return candidate
    return None


def _probe_writable_directory(path: Path) -> tuple[bool, str]:
    """Check write access with a temporary file and always remove the probe."""

    probe_dir = path if path.exists() else _nearest_existing_directory(path)
    if probe_dir is None or not probe_dir.is_dir():
        return False, "no existing parent directory is available"
    probe_path: str | None = None
    try:
        descriptor, probe_path = tempfile.mkstemp(prefix=".orbiqt-preflight-", dir=probe_dir)
        os.close(descriptor)
        return True, "writable"
    except OSError:
        return False, "directory is not writable"
    finally:
        if probe_path is not None:
            try:
                os.unlink(probe_path)
            except OSError:
                pass


def _check_catalog(preflight: Preflight, settings: Settings) -> CatalogService | None:
    try:
        catalog = CatalogService(settings.catalog_config_path)
        pairs = {
            str(satellite.norad_id): str(satellite.station_id)
            for satellite in catalog.satellites()
        }
        if pairs != EXPECTED_MISSION_PAIRS:
            preflight.report(
                "FAIL",
                "ORBIQT_CATALOG_PATH must preserve ISS 25544 at kmitl and SDGSAT-1 49387 at miyun.",
            )
            return None
        preflight.report("PASS", "ORBIQT_CATALOG_PATH loads and preserves the supported mission roster.")
        return catalog
    except Exception as error:
        preflight.report(
            "FAIL",
            f"ORBIQT_CATALOG_PATH could not load a valid catalog ({type(error).__name__}); check the configured catalog file.",
        )
        return None


def _check_ranker(preflight: Preflight, settings: Settings, catalog: CatalogService | None) -> None:
    try:
        ranker = PairwiseRanker.load(settings.ranker_path)
    except Exception as error:
        preflight.report(
            "FAIL",
            f"ORBIQT_RANKER_PATH or its metadata is unavailable or invalid ({type(error).__name__}).",
        )
        return

    if tuple(ranker.metadata.get("features", ())) != FEATURES:
        preflight.report("FAIL", "Canonical ranker metadata does not match the serving feature contract.")
        return
    if catalog is not None and not ranker.roster_matches(catalog):
        preflight.report("FAIL", "Canonical ranker metadata roster does not match ORBIQT_CATALOG_PATH.")
        return
    preflight.report("PASS", "Canonical ranker artifact, metadata, feature contract, and roster are available.")


def _check_database(preflight: Preflight, settings: Settings) -> None:
    path = Path(settings.database_path).expanduser()
    if path.exists():
        if not path.is_file():
            preflight.report("FAIL", "ORBIQT_DATABASE_PATH points to a non-file path.")
            return
        try:
            with sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) as connection:
                connection.execute("SELECT 1").fetchone()
            preflight.report("PASS", "ORBIQT_DATABASE_PATH is an accessible SQLite database.")
            return
        except (OSError, sqlite3.Error, ValueError):
            preflight.report("FAIL", "ORBIQT_DATABASE_PATH exists but cannot be opened read-only as SQLite.")
            return

    can_write, detail = _probe_writable_directory(path.parent)
    if can_write:
        preflight.report(
            "PASS",
            "ORBIQT_DATABASE_PATH does not exist; its parent directory can support SQLite initialization.",
        )
    else:
        preflight.report("FAIL", f"ORBIQT_DATABASE_PATH is absent and its parent is unusable ({detail}).")


def _check_cache(preflight: Preflight, setting_name: str, configured_path: str) -> None:
    path = Path(configured_path).expanduser()
    if path.exists() and not path.is_dir():
        preflight.report("FAIL", f"{setting_name} must point to a directory.")
        return
    can_write, detail = _probe_writable_directory(path)
    if can_write:
        suffix = "already exists and is writable" if path.exists() else "can be created under a writable parent"
        preflight.report("PASS", f"{setting_name} {suffix}.")
    else:
        preflight.report("FAIL", f"{setting_name} is not usable ({detail}).")


def _check_cpss_assets(preflight: Preflight, settings: Settings) -> None:
    assets = (
        ("ORBIQT_CPSS_CHECKPOINT_PATH", settings.cpss_checkpoint_path),
        ("ORBIQT_CPSS_BINS_PATH", settings.cpss_bins_path),
        ("ORBIQT_CPSS_MISSION_CONFIG_PATH", settings.cpss_mission_config_path),
        ("ORBIQT_CPSS_FLEET_SEED_PATH", settings.cpss_fleet_seed_path),
    )
    missing = [name for name, path in assets if not Path(path).expanduser().is_file()]
    if missing:
        preflight.report("FAIL", f"Packaged CPSS asset(s) missing: {', '.join(missing)}.")
        return
    preflight.report("PASS", "Packaged CPSS checkpoint and seed assets are present; policy was not loaded.")


def _historical_header(path: Path) -> tuple[set[str] | None, str | None]:
    if not path.is_file():
        return None, "file is missing"
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream)
            header = next(reader, None)
            first_row = next(reader, None)
        if not header:
            return None, "file has no header row"
        if first_row is None:
            return None, "file has no data rows"
        if len(set(header)) != len(header):
            return None, "header contains duplicate columns"
        missing = HISTORICAL_REQUIRED_COLUMNS - set(header)
        if missing:
            return None, f"required columns are missing: {', '.join(sorted(missing))}"
        return set(header), None
    except (OSError, UnicodeError, csv.Error) as error:
        return None, f"file could not be read ({type(error).__name__})"


def _check_historical(preflight: Preflight, settings: Settings, required: bool) -> None:
    _header, problem = _historical_header(Path(settings.dataset_path).expanduser())
    if problem is None:
        preflight.report("PASS", "ORBIQT_DATASET_PATH is readable and has the historical replay columns.")
        return
    level = "FAIL" if required else "WARN"
    preflight.report(
        level,
        f"ORBIQT_DATASET_PATH {problem}; historical replay is unavailable. Supply the separately managed historical v2 CSV.",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--require-historical",
        action="store_true",
        help="fail when the historical CSV is missing, unreadable, or lacks required columns",
    )
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    preflight = Preflight()

    catalog = _check_catalog(preflight, settings)
    _check_ranker(preflight, settings, catalog)
    _check_database(preflight, settings)
    _check_cache(preflight, "ORBIQT_TLE_CACHE_DIR", settings.tle_cache_dir)
    _check_cache(preflight, "ORBIQT_SPACE_WEATHER_CACHE_DIR", settings.space_weather_cache_dir)
    _check_cpss_assets(preflight, settings)
    _check_historical(preflight, settings, args.require_historical)

    print(f"Preflight complete: {preflight.errors} error(s), {preflight.warnings} warning(s).")
    return 1 if preflight.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
