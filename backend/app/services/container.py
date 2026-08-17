"""Dependency container for the physics and pairwise-ranking runtime."""

from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings
from ..db import Database
from ..ingest.tle import TLEStore
from .weather import WeatherService
from .ranker import PairwiseRanker


@dataclass
class AppServices:
    settings: Settings
    db: Database
    tle_store: TLEStore
    weather: WeatherService
    ranker: PairwiseRanker | None
    ranker_error: str | None = None


def build_services(settings: Settings) -> AppServices:
    db = Database(settings.database_path)
    tle_store = TLEStore(db)
    weather = WeatherService(db, settings)
    ranker: PairwiseRanker | None = None
    ranker_error: str | None = None
    try:
        ranker = PairwiseRanker.load(settings.ranker_path)
    except Exception as error:
        ranker_error = str(error)
    return AppServices(
        settings=settings,
        db=db,
        tle_store=tle_store,
        weather=weather,
        ranker=ranker,
        ranker_error=ranker_error,
    )
