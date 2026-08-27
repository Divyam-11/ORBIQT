from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import legacy
from app.config import Settings
from app.db import Database
from app.ingest import tle as tle_module
from app.ingest.celestrak import TLEFetchError, TLERecord
from app.ingest.tle import TLEStore, TLESnapshot
from app.services.catalog import CatalogService
from app.services.container import build_services


UTC = timezone.utc
ISS_LINE1 = "1 25544U 98067A   26227.79314638  .00005207  00000+0  10100-3 0  9998"
ISS_LINE2 = "2 25544  51.6333   5.0907 0007602  50.2947 309.8710 15.49453975580997"


class OneSatelliteCatalog:
    config_path = Path("catalog.yaml")

    def __init__(self) -> None:
        self.entry = SimpleNamespace(name="ISS (ZARYA)", norad_id=25544)

    def satellites(self):
        return [self.entry]

    def satellite(self, value):
        if str(value).strip().casefold() in {self.entry.name.casefold(), str(self.entry.norad_id)}:
            return self.entry
        raise KeyError(value)


def _record(*, source: str = "celestrak", fetched_at: datetime | None = None) -> TLERecord:
    return TLERecord(
        norad_id=25544,
        name="ISS (ZARYA)",
        line1=ISS_LINE1,
        line2=ISS_LINE2,
        epoch=datetime(2026, 8, 15, tzinfo=UTC),
        source=source,
        cache_path=None,
        fetched_at=fetched_at or datetime.now(UTC),
    )


def test_snapshot_freshness_uses_epoch_thresholds() -> None:
    now = datetime.now(UTC)

    fresh = TLESnapshot(1, 25544, "ISS", ISS_LINE1, ISS_LINE2, now - timedelta(hours=23), now)
    stale = TLESnapshot(2, 25544, "ISS", ISS_LINE1, ISS_LINE2, now - timedelta(hours=24), now)
    expired = TLESnapshot(3, 25544, "ISS", ISS_LINE1, ISS_LINE2, now - timedelta(hours=200), now)

    assert fresh.freshness == "fresh"
    assert stale.freshness == "stale"
    assert expired.freshness == "expired"


def test_catalog_bootstrap_uses_shared_fetcher_and_has_no_builtin_tles(monkeypatch, tmp_path: Path) -> None:
    calls: list[tuple[int, bool]] = []

    def fake_fetch(norad_id, cache_dir, *, force_refresh=False, timeout=30):
        calls.append((int(norad_id), force_refresh))
        return _record()

    monkeypatch.setattr(tle_module, "fetch_tle", fake_fetch)
    settings = Settings(database_path=str(tmp_path / "tle.db"), tle_cache_dir=str(tmp_path / "cache"))
    store = TLEStore(Database(settings.database_path), OneSatelliteCatalog(), settings)

    assert not hasattr(tle_module, "BUILTIN_TLES")
    assert store.names() == ["ISS (ZARYA)"]
    assert calls == [(25544, False)]
    assert store.snapshot("ISS (ZARYA)").source == "celestrak"


def test_failed_lazy_refresh_keeps_last_known_good_snapshot(monkeypatch, tmp_path: Path) -> None:
    settings = Settings(database_path=str(tmp_path / "tle.db"), tle_cache_dir=str(tmp_path / "cache"))
    catalog = OneSatelliteCatalog()

    monkeypatch.setattr(tle_module, "fetch_tle", lambda *args, **kwargs: _record())
    store = TLEStore(Database(settings.database_path), catalog, settings)
    original = store.snapshot("ISS (ZARYA)")
    original.fetched_at = datetime.now(UTC) - timedelta(hours=25)

    def fail_fetch(*args, **kwargs):
        raise TLEFetchError("offline")

    monkeypatch.setattr(tle_module, "fetch_tle", fail_fetch)
    returned = store.ensure_fresh("ISS (ZARYA)")

    assert returned.line1 == original.line1
    assert returned.epoch == original.epoch
    assert store.refresh_errors["ISS (ZARYA)"] == "offline"


def test_cached_record_keeps_file_fetch_age(monkeypatch, tmp_path: Path) -> None:
    fetched_at = datetime.now(UTC) - timedelta(hours=25)
    settings = Settings(database_path=str(tmp_path / "tle.db"), tle_cache_dir=str(tmp_path / "cache"))

    monkeypatch.setattr(
        tle_module,
        "fetch_tle",
        lambda *args, **kwargs: _record(source="cache", fetched_at=fetched_at),
    )
    store = TLEStore(Database(settings.database_path), OneSatelliteCatalog(), settings)

    snapshot = store.snapshot("ISS (ZARYA)")
    assert snapshot.source == "cache"
    assert snapshot.fetched_at == fetched_at


def test_build_services_survives_catalog_provider_failure(monkeypatch, tmp_path: Path) -> None:
    def fail_fetch(*args, **kwargs):
        raise TLEFetchError("Celestrak offline")

    monkeypatch.setattr(tle_module, "fetch_tle", fail_fetch)
    services = build_services(
        Settings(
            database_path=str(tmp_path / "tle.db"),
            tle_cache_dir=str(tmp_path / "cache"),
        )
    )

    assert services.tle_seed_error is not None
    assert "ISS (ZARYA)" in services.tle_seed_error
    assert "SDGSAT-1" in services.tle_seed_error


def test_expired_snapshot_returns_conflict_in_simulate_pass(tmp_path: Path) -> None:
    settings = Settings(database_path=str(tmp_path / "tle.db"))
    database = Database(settings.database_path)
    store = TLEStore(database)
    store.register(
        "ISS (ZARYA)",
        25544,
        "1 25544U 98067A   24001.00000000  .00000000  00000-0  00000-0 0  9990",
        "2 25544  51.6400  10.0000 0005000  20.0000  30.0000 15.50000000400000",
    )
    services = SimpleNamespace(
        settings=settings,
        catalog=CatalogService(),
        tle_store=store,
        ranker=None,
        ranker_status="fallback",
    )
    app = FastAPI()
    app.state.services = services
    app.include_router(legacy.router)

    response = TestClient(app).post("/simulate-pass", json={"satellite_name": "ISS (ZARYA)"})

    assert response.status_code == 409
    payload = response.json()["detail"]
    assert payload["code"] == "TLE_EXPIRED"
    assert payload["detail"]["epoch"].startswith("2024-01-01")
    assert payload["detail"]["age_hours"] > 72.0
