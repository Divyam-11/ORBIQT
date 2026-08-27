"""TLE loading, persistence, and catalog-scoped runtime refresh helpers."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TYPE_CHECKING

from skyfield.api import EarthSatellite, load

from ..db import Database
from ..utils import utc_now
from .celestrak import TLEFetchError, TLERecord, fetch_tle


if TYPE_CHECKING:
    from ..config import Settings
    from ..services.catalog import CatalogService


LOGGER = logging.getLogger(__name__)
UTC = timezone.utc
DEFAULT_TLE_WARN_AGE_HOURS = 24.0
DEFAULT_TLE_MAX_AGE_HOURS = 72.0
DEFAULT_TLE_REFRESH_INTERVAL_HOURS = 24.0
DEFAULT_TLE_CACHE_DIR = Path(__file__).resolve().parents[2] / "data" / "tle_cache"


def _as_utc(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass
class TLESnapshot:
    id: int | None
    norad_id: int
    name: str
    line1: str
    line2: str
    epoch: datetime
    fetched_at: datetime
    source: str = "persisted"
    cache_path: Path | None = None
    warn_age_hours: float = DEFAULT_TLE_WARN_AGE_HOURS
    max_age_hours: float = DEFAULT_TLE_MAX_AGE_HOURS

    @property
    def age_hours(self) -> float:
        return max(0.0, (utc_now() - _as_utc(self.epoch)).total_seconds() / 3600.0)

    @property
    def freshness(self) -> str:
        """Classify propagation safety using the element epoch, not fetch time."""

        age_hours = self.age_hours
        if age_hours >= float(self.max_age_hours):
            return "expired"
        if age_hours >= float(self.warn_age_hours):
            return "stale"
        return "fresh"

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(f"{self.line1}\n{self.line2}".encode()).hexdigest()


class TLEStore:
    """Keep real element sets for the configured catalog and CPSS seed fleet.

    The live mission catalog is the only source used during application
    bootstrap. Profile seeding may subsequently register its own fleet
    elements for CPSS; that compatibility path is intentionally retained and
    is separate from the catalog refresh policy.
    """

    def __init__(
        self,
        db: Database,
        catalog: CatalogService | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.db = db
        self.catalog = catalog
        self.settings = settings
        self.ts = load.timescale()
        self.warn_age_hours = float(getattr(settings, "tle_warn_age_hours", DEFAULT_TLE_WARN_AGE_HOURS))
        self.max_age_hours = float(getattr(settings, "tle_max_age_hours", DEFAULT_TLE_MAX_AGE_HOURS))
        self.refresh_interval_hours = float(
            getattr(settings, "tle_refresh_interval_hours", DEFAULT_TLE_REFRESH_INTERVAL_HOURS)
        )
        configured_cache_dir = getattr(settings, "tle_cache_dir", None)
        if configured_cache_dir:
            self.cache_dir = Path(configured_cache_dir).expanduser()
        else:
            catalog_config = getattr(getattr(catalog, "config", None), "tle_cache_path", None)
            self.cache_dir = Path(catalog_config) if catalog_config else DEFAULT_TLE_CACHE_DIR
        self._satellites: dict[str, EarthSatellite] = {}
        self._snapshots: dict[str, TLESnapshot] = {}
        self.bootstrap_errors: dict[str, str] = {}
        self.refresh_errors: dict[str, str] = {}

        # Persisted state is the offline starting point. The catalog fetch
        # then replaces gaps or newer cache entries without inventing a seed.
        self.load_persisted()
        if self.catalog is not None:
            self.bootstrap_from_catalog()

    # ── catalog helpers ──────────────────────────────────────────────────
    def _catalog_satellites(self) -> list[Any]:
        if self.catalog is None:
            return []
        return list(self.catalog.satellites())

    def _catalog_entry(self, name_or_norad: str | int) -> Any | None:
        if self.catalog is None:
            return None
        try:
            return self.catalog.satellite(name_or_norad)
        except (KeyError, ValueError, TypeError):
            return None

    def _catalog_entry_for_norad(self, norad_id: int) -> Any | None:
        for entry in self._catalog_satellites():
            if int(entry.norad_id) == int(norad_id):
                return entry
        return None

    def _canonical_name(self, norad_id: int, fallback: str) -> str:
        entry = self._catalog_entry_for_norad(norad_id)
        return str(entry.name).strip() if entry is not None else str(fallback).strip()

    def _snapshot_for_norad(self, norad_id: int) -> TLESnapshot | None:
        for snapshot in self._snapshots.values():
            if int(snapshot.norad_id) == int(norad_id):
                return snapshot
        return None

    def _snapshot_with_source(
        self,
        snapshot: TLESnapshot,
        *,
        source: str,
        fetched_at: datetime | None = None,
        cache_path: Path | None = None,
    ) -> TLESnapshot:
        return TLESnapshot(
            id=snapshot.id,
            norad_id=snapshot.norad_id,
            name=snapshot.name,
            line1=snapshot.line1,
            line2=snapshot.line2,
            epoch=snapshot.epoch,
            fetched_at=_as_utc(fetched_at or snapshot.fetched_at),
            source=source,
            cache_path=cache_path or snapshot.cache_path,
            warn_age_hours=self.warn_age_hours,
            max_age_hours=self.max_age_hours,
        )

    # ── persistence ──────────────────────────────────────────────────────
    def load_persisted(self) -> None:
        catalog_norads = (
            {int(entry.norad_id) for entry in self._catalog_satellites()}
            if self.catalog is not None
            else None
        )
        rows = self.db.query_all(
            "SELECT t.id,t.norad_id,t.line1,t.line2,t.epoch,t.fetched_at,s.name "
            "FROM tle_snapshots t JOIN satellites s ON s.norad_id=t.norad_id "
            "WHERE t.id IN (SELECT MAX(id) FROM tle_snapshots GROUP BY norad_id)"
        )
        for row in rows:
            try:
                norad_id = int(row["norad_id"])
                if catalog_norads is not None and norad_id not in catalog_norads:
                    continue
                name = self._canonical_name(norad_id, str(row["name"]))
                satellite = EarthSatellite(row["line1"], row["line2"], name, self.ts)
                epoch = _as_utc(str(row["epoch"]))
                fetched = _as_utc(str(row["fetched_at"]))
            except (KeyError, ValueError, TypeError):
                continue
            self._satellites[name] = satellite
            self._snapshots[name] = TLESnapshot(
                id=int(row["id"]),
                norad_id=norad_id,
                name=name,
                line1=str(row["line1"]),
                line2=str(row["line2"]),
                epoch=epoch,
                fetched_at=fetched,
                source="persisted",
                warn_age_hours=self.warn_age_hours,
                max_age_hours=self.max_age_hours,
            )

    def _persist_snapshot(
        self,
        name: str,
        norad_id: int,
        line1: str,
        line2: str,
        epoch: datetime,
        *,
        fetched_at: datetime | None = None,
        source: str = "persisted",
        cache_path: Path | None = None,
    ) -> TLESnapshot:
        normalized_epoch = _as_utc(epoch)
        normalized_fetched = _as_utc(fetched_at or utc_now())
        epoch_text = normalized_epoch.isoformat()
        self.db.execute(
            "INSERT OR IGNORE INTO tle_snapshots(norad_id,line1,line2,epoch,fetched_at) VALUES(?,?,?,?,?)",
            (norad_id, line1, line2, epoch_text, normalized_fetched.isoformat()),
        )
        row = self.db.query_one(
            "SELECT id,fetched_at FROM tle_snapshots "
            "WHERE norad_id=? AND line1=? AND line2=? AND epoch=? "
            "ORDER BY id DESC LIMIT 1",
            (norad_id, line1, line2, epoch_text),
        )
        if row is None:
            return TLESnapshot(
                id=None,
                norad_id=norad_id,
                name=name,
                line1=line1,
                line2=line2,
                epoch=normalized_epoch,
                fetched_at=normalized_fetched,
                source=source,
                cache_path=cache_path,
                warn_age_hours=self.warn_age_hours,
                max_age_hours=self.max_age_hours,
            )

        stored_fetched = _as_utc(str(row["fetched_at"]))
        # A real provider response can reuse the same epoch for a retry. Move
        # its fetch timestamp forward so refresh policy does not trigger
        # another request on every prediction.
        if source == "celestrak":
            self.db.execute(
                "UPDATE tle_snapshots SET fetched_at=? WHERE id=?",
                (normalized_fetched.isoformat(), int(row["id"])),
            )
            stored_fetched = normalized_fetched
        return TLESnapshot(
            id=int(row["id"]),
            norad_id=norad_id,
            name=name,
            line1=line1,
            line2=line2,
            epoch=normalized_epoch,
            fetched_at=stored_fetched,
            source=source,
            cache_path=cache_path,
            warn_age_hours=self.warn_age_hours,
            max_age_hours=self.max_age_hours,
        )

    def _store_elements(
        self,
        name: str,
        norad_id: int,
        line1: str,
        line2: str,
        *,
        epoch: datetime | None = None,
        fetched_at: datetime | None = None,
        source: str = "registered",
        cache_path: Path | None = None,
    ) -> TLESnapshot:
        key = name.strip()
        satellite = EarthSatellite(line1, line2, key, self.ts)
        raw_epoch = epoch or satellite.epoch.utc_datetime()
        normalized_epoch = _as_utc(raw_epoch)
        self._satellites[key] = satellite
        snapshot = self._persist_snapshot(
            key,
            int(norad_id),
            line1,
            line2,
            normalized_epoch,
            fetched_at=fetched_at,
            source=source,
            cache_path=cache_path,
        )
        self._snapshots[key] = snapshot
        self.db.execute(
            "INSERT INTO satellites(norad_id,name,rf_config_json) VALUES(?,?,?) "
            "ON CONFLICT(norad_id) DO UPDATE SET name=excluded.name",
            (int(norad_id), key, "{}"),
        )
        return snapshot

    # ── catalog bootstrap and refresh ────────────────────────────────────
    def _apply_record(self, name: str, record: TLERecord) -> TLESnapshot:
        norad_id = int(record.norad_id)
        key = self._canonical_name(norad_id, name)
        existing = self._snapshot_for_norad(norad_id)
        record_epoch = _as_utc(record.epoch)
        record_source = str(getattr(record, "source", "celestrak"))
        record_fetched_at = getattr(record, "fetched_at", None)
        if existing is not None:
            same_elements = (
                existing.epoch == record_epoch
                and existing.line1 == record.line1
                and existing.line2 == record.line2
            )
            if record_source == "cache" and same_elements:
                # Surface that the current input came from local cache while
                # preserving the original DB identity and element age.
                if existing.source in {"persisted", "cache"}:
                    snapshot = self._snapshot_with_source(
                        existing,
                        source="cache",
                        fetched_at=record_fetched_at,
                        cache_path=getattr(record, "cache_path", None),
                    )
                    self._satellites[key] = EarthSatellite(record.line1, record.line2, key, self.ts)
                    self._snapshots[key] = snapshot
                    return snapshot
                return existing
            if record_source == "cache" and record_epoch < existing.epoch:
                return existing

        return self._store_elements(
            key,
            norad_id,
            record.line1,
            record.line2,
            epoch=record_epoch,
            fetched_at=record_fetched_at,
            source=record_source,
            cache_path=getattr(record, "cache_path", None),
        )

    def bootstrap_from_catalog(self) -> dict[str, str]:
        """Fill the configured roster from the cache or Celestrak.

        Each satellite is independent: one provider failure is recorded and
        does not prevent the API from starting or the other satellite from
        becoming available.
        """

        self.bootstrap_errors.clear()
        for entry in self._catalog_satellites():
            name = str(entry.name).strip()
            norad_id = int(entry.norad_id)
            try:
                record = fetch_tle(norad_id, self.cache_dir)
                self._apply_record(name, record)
            except Exception as error:  # provider and element parsing are per-object failures
                self.bootstrap_errors[name] = str(error)
                LOGGER.warning("TLE bootstrap failed for %s (%s): %s", name, norad_id, error)
        return dict(self.bootstrap_errors)

    def _refresh_entry(self, entry: Any) -> tuple[TLERecord, TLESnapshot]:
        name = str(entry.name).strip()
        record = fetch_tle(int(entry.norad_id), self.cache_dir, force_refresh=True)
        snapshot = self._apply_record(name, record)
        return record, snapshot

    def refresh_satellite(self, name_or_norad: str | int) -> TLESnapshot:
        """Force one catalog satellite through the shared TLE fetcher."""

        entry = self._catalog_entry(name_or_norad)
        if entry is None:
            raise KeyError(f"Unknown catalog satellite '{name_or_norad}'.")
        name = str(entry.name).strip()
        existing = self._snapshot_for_norad(int(entry.norad_id))
        try:
            _record, snapshot = self._refresh_entry(entry)
        except Exception as error:
            self.refresh_errors[name] = str(error)
            if existing is not None:
                return existing
            raise TLEFetchError(f"Unable to refresh TLE for {name} ({entry.norad_id}): {error}") from error
        self.refresh_errors.pop(name, None)
        return snapshot

    def ensure_fresh(self, name_or_norad: str | int) -> TLESnapshot:
        """Refresh an old fetch timestamp, then return the current snapshot.

        Provider failure is deliberately non-fatal when a last-known-good
        snapshot exists. The epoch freshness gate is applied by the serving
        layer after this method returns.
        """

        entry = self._catalog_entry(name_or_norad)
        key = str(entry.name).strip() if entry is not None else str(name_or_norad).strip()
        snapshot = self._snapshots.get(key)
        if snapshot is None and entry is not None:
            snapshot = self._snapshot_for_norad(int(entry.norad_id))
            if snapshot is not None and snapshot.name != key:
                snapshot = self._snapshot_with_source(snapshot, source=snapshot.source)
                self._snapshots[key] = snapshot
        if snapshot is None:
            raise KeyError(f"No TLE snapshot is available for {key}.")

        fetched_age_hours = max(0.0, (utc_now() - _as_utc(snapshot.fetched_at)).total_seconds() / 3600.0)
        if entry is not None and fetched_age_hours >= self.refresh_interval_hours:
            # refresh_satellite retains the old snapshot when the provider is
            # unavailable, which is the required cache-plus-last-known-good
            # behaviour.
            snapshot = self.refresh_satellite(int(entry.norad_id))
        return snapshot

    def refresh_catalog(self) -> dict[str, Any]:
        """Force-refresh every configured satellite and return each outcome."""

        self.refresh_errors.clear()
        outcomes: dict[str, dict[str, Any]] = {}
        for entry in self._catalog_satellites():
            name = str(entry.name).strip()
            norad_id = int(entry.norad_id)
            try:
                record, snapshot = self._refresh_entry(entry)
                status = "refreshed" if str(getattr(record, "source", "")) == "celestrak" else "cache"
                outcome: dict[str, Any] = {
                    "name": name,
                    "norad_id": norad_id,
                    "status": status,
                    "source": snapshot.source,
                    "freshness": snapshot.freshness,
                    "epoch": snapshot.epoch.isoformat(),
                    "age_hours": snapshot.age_hours,
                }
            except Exception as error:
                self.refresh_errors[name] = str(error)
                snapshot = self._snapshot_for_norad(norad_id)
                outcome = {
                    "name": name,
                    "norad_id": norad_id,
                    "status": "error",
                    "error": str(error),
                }
                if snapshot is not None:
                    outcome.update(
                        {
                            "source": snapshot.source,
                            "freshness": snapshot.freshness,
                            "epoch": snapshot.epoch.isoformat(),
                            "age_hours": snapshot.age_hours,
                        }
                    )
            outcomes[name] = outcome

        health = self.catalog_health()
        return {
            "refreshed_at": utc_now().isoformat(),
            "outcomes": outcomes,
            "degraded": health["degraded"],
            "source": health["source"],
        }

    # ── store access ─────────────────────────────────────────────────────
    def register(self, name: str, norad_id: int, line1: str, line2: str) -> TLESnapshot:
        """Add or replace elements for a seeded fleet object.

        Used when seeding a CPSS fleet from a packaged element set; live
        catalog refreshes remain the source of truth for the active roster.
        """

        return self._store_elements(name.strip(), norad_id, line1, line2, source="seed")

    def names(
        self,
        query: str | None = None,
        limit: int | None = None,
        *,
        include_unmanaged: bool = False,
    ) -> list[str]:
        if self.catalog is not None and not include_unmanaged:
            names = [
                str(entry.name).strip()
                for entry in self._catalog_satellites()
                if str(entry.name).strip() in self._satellites
            ]
        else:
            names = sorted(self._satellites)
        if query:
            needle = query.strip().lower()
            names = [name for name in names if needle in name.lower()]
        if limit:
            names = names[: max(1, int(limit))]
        return names

    def get(self, name: str) -> EarthSatellite:
        key = name.strip()
        satellite = self._satellites.get(key)
        if satellite is None:
            suggestions = [
                candidate
                for candidate in self.names(include_unmanaged=True)
                if key.lower() in candidate.lower() or candidate.lower() in key.lower()
            ]
            detail = f"Unknown satellite '{key}'."
            if suggestions:
                detail += f" Did you mean: {', '.join(suggestions[:3])}?"
            raise KeyError(detail)
        return satellite

    def snapshot(self, name: str) -> TLESnapshot:
        return self._snapshots[name.strip()]

    def by_norad(self, norad_id: int) -> tuple[str, EarthSatellite] | None:
        if self.catalog is not None and self._catalog_entry_for_norad(int(norad_id)) is None:
            return None
        for name, satellite in self._satellites.items():
            if int(getattr(satellite, "model", satellite).satnum) == int(norad_id):
                return name, satellite
        return None

    def catalog_health(self) -> dict[str, Any]:
        """Summarize active-catalog element availability for list endpoints."""

        if self.catalog is None:
            return {"degraded": False, "source": "runtime_tle"}
        snapshots = [self._snapshot_for_norad(int(entry.norad_id)) for entry in self._catalog_satellites()]
        degraded = any(snapshot is None or snapshot.freshness != "fresh" for snapshot in snapshots)
        if any(snapshot is None for snapshot in snapshots):
            source = "tle_unavailable"
        else:
            sources = {str(snapshot.source) for snapshot in snapshots if snapshot is not None}
            source = next(iter(sources)) if len(sources) == 1 else "mixed"
        return {"degraded": degraded, "source": source}

    def metadata(self, name: str) -> dict[str, Any]:
        snapshot = self.snapshot(name)
        return {
            "name": snapshot.name,
            "norad_id": snapshot.norad_id,
            "epoch": snapshot.epoch.isoformat(),
            "age_hours": snapshot.age_hours,
            "freshness": snapshot.freshness,
            "fetched_at": snapshot.fetched_at.isoformat(),
            "source": snapshot.source,
            "hash": snapshot.content_hash,
        }
