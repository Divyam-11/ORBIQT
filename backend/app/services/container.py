"""Dependency container assembled once by the FastAPI application."""

from __future__ import annotations

from dataclasses import dataclass

from ..config import Settings
from ..db import Database
from ..ingest.satnogs import SatNOGSHarvester
from ..ingest.tle import TLEStore
from ..ml.registry import ModelRegistry
from .calibration import CalibrationService
from .commitments import CommitmentService
from .contacts import ContactService
from .explain import ExplanationService
from .forecaster import CapacityForecaster
from .planner import Planner
from .reliability import ReliabilityService
from .replay import ReplayService
from .repositories import PlanRepository, ProductRepository
from .weather import WeatherService


@dataclass
class AppServices:
    settings: Settings
    db: Database
    tle_store: TLEStore
    contacts: ContactService
    weather: WeatherService
    forecaster: CapacityForecaster
    planner: Planner
    reliability: ReliabilityService
    products: ProductRepository
    plans: PlanRepository
    commitments: CommitmentService
    explanations: ExplanationService
    replay: ReplayService
    calibration: CalibrationService
    satnogs: SatNOGSHarvester
    registry: ModelRegistry


def build_services(settings: Settings) -> AppServices:
    db = Database(settings.database_path)
    tle_store = TLEStore(db)
    contacts = ContactService(db, tle_store, settings)
    weather = WeatherService(db, settings)
    forecaster = CapacityForecaster(db, contacts, weather, settings)
    planner = Planner(settings)
    reliability = ReliabilityService(planner, settings)
    products = ProductRepository(db)
    plans = PlanRepository(db)
    commitments = CommitmentService(db, contacts, forecaster)
    explanations = ExplanationService()
    replay = ReplayService(db, contacts, forecaster, products, plans, commitments)
    calibration = CalibrationService(db)
    satnogs = SatNOGSHarvester(db)
    registry = ModelRegistry(db)
    return AppServices(
        settings=settings,
        db=db,
        tle_store=tle_store,
        contacts=contacts,
        weather=weather,
        forecaster=forecaster,
        planner=planner,
        reliability=reliability,
        products=products,
        plans=plans,
        commitments=commitments,
        explanations=explanations,
        replay=replay,
        calibration=calibration,
        satnogs=satnogs,
        registry=registry,
    )

