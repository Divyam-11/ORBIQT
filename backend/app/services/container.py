"""Dependency container for the physics and pairwise-ranking runtime."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..config import Settings
from ..db import Database
from ..ingest.tle import TLEStore
from .catalog import CatalogService
from .weather import WeatherService
from .space_weather import SpaceWeatherService
from .ranker import PairwiseRanker, RankerConfigurationError
from .profiles import ProfileStore
from .gemini import GeminiNarrativeService


LOGGER = logging.getLogger(__name__)


@dataclass
class AppServices:
    settings: Settings
    db: Database
    tle_store: TLEStore
    catalog: CatalogService
    weather: WeatherService
    space_weather: SpaceWeatherService
    ranker: PairwiseRanker | None
    profiles: ProfileStore
    gemini: GeminiNarrativeService
    ranker_error: str | None = None
    ranker_status: str = "fallback"
    tle_seed_error: str | None = None
    fleet_seed_error: str | None = None


def build_services(settings: Settings) -> AppServices:
    db = Database(settings.database_path)
    catalog = CatalogService(settings.catalog_config_path)
    tle_store = TLEStore(db, catalog, settings)
    tle_seed_error = None
    if tle_store.bootstrap_errors:
        tle_seed_error = "; ".join(
            f"{name}: {message}" for name, message in tle_store.bootstrap_errors.items()
        )
    weather = WeatherService(db, settings)
    space_weather = SpaceWeatherService(
        db,
        settings,
        config=catalog.config.space_weather,
        cache_dir=catalog.config.space_weather_cache_path,
    )
    ranker: PairwiseRanker | None = None
    ranker_error: str | None = None
    ranker_status = "fallback"
    try:
        candidate = PairwiseRanker.load(settings.ranker_path)
        if candidate.roster_matches(catalog):
            ranker = candidate
            ranker_status = "loaded"
        else:
            ranker_error = "The pairwise ranker was trained for a different satellite/station roster."
            ranker_status = "retraining_for_new_roster"
            LOGGER.warning(
                "Pairwise ranker paused: artifact roster does not match the live mission catalog; "
                "physics responses will continue without learned ranking."
            )
    except Exception as error:
        ranker_error = str(error)
        # A feature-contract mismatch is expected while the new roster is
        # being retrained.  It must degrade ranking, not take down physics.
        ranker_status = "retraining_for_new_roster" if isinstance(error, RankerConfigurationError) else "fallback"
        if ranker_status == "retraining_for_new_roster":
            LOGGER.warning(
                "Pairwise ranker paused while its feature contract is retrained: %s",
                error,
            )

    profiles = ProfileStore(db, tle_store)
    gemini = GeminiNarrativeService(settings)
    fleet_seed_error: str | None = None
    try:
        if profiles.seed_from_file(settings.cpss_fleet_seed_path) is None:
            fleet_seed_error = f"No fleet seed applied from {settings.cpss_fleet_seed_path}"
    except Exception as error:  # seeding must never block application start
        fleet_seed_error = str(error)

    return AppServices(
        settings=settings,
        db=db,
        tle_store=tle_store,
        catalog=catalog,
        weather=weather,
        space_weather=space_weather,
        ranker=ranker,
        profiles=profiles,
        gemini=gemini,
        ranker_error=ranker_error,
        ranker_status=ranker_status,
        tle_seed_error=tle_seed_error,
        fleet_seed_error=fleet_seed_error,
    )
