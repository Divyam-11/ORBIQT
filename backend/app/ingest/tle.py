"""TLE loading, persistence, and safe refresh helpers."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from skyfield.api import EarthSatellite, load

from ..db import Database
from ..utils import utc_now


BUILTIN_TLES: dict[str, tuple[int, str, str]] = {
    "SENTINEL-1A": (
        39634,
        "1 39634U 14016A   23245.50000000  .00000000  00000-0  00000-0 0  9997",
        "2 39634  98.1800  40.0000 0001000   0.0000 360.0000 14.59000000500005",
    ),
    "ISS (ZARYA)": (
        25544,
        "1 25544U 98067A   24001.00000000  .00000000  00000-0  00000-0 0  9990",
        "2 25544  51.6400  10.0000 0005000  20.0000  30.0000 15.50000000400000",
    ),
    "NOAA 19": (
        33591,
        "1 33591U 09005A   24001.00000000  .00000000  00000-0  00000-0 0  9993",
        "2 33591  99.1000  20.0000 0014000  80.0000 280.0000 14.10000000750000",
    ),
}


@dataclass
class TLESnapshot:
    id: int | None
    norad_id: int
    name: str
    line1: str
    line2: str
    epoch: datetime
    fetched_at: datetime

    @property
    def age_hours(self) -> float:
        return max(0.0, (utc_now() - self.epoch).total_seconds() / 3600.0)

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(f"{self.line1}\n{self.line2}".encode()).hexdigest()


class TLEStore:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.ts = load.timescale()
        self._satellites: dict[str, EarthSatellite] = {}
        self._snapshots: dict[str, TLESnapshot] = {}
        self.load_builtin()
        self.load_persisted()

    def load_builtin(self) -> None:
        for name, (norad_id, line1, line2) in BUILTIN_TLES.items():
            satellite = EarthSatellite(line1, line2, name, self.ts)
            raw_epoch = satellite.epoch.utc_datetime()
            epoch = raw_epoch.replace(tzinfo=timezone.utc) if raw_epoch.tzinfo is None else raw_epoch.astimezone(timezone.utc)
            self._satellites[name] = satellite
            self._snapshots[name] = self._persist_snapshot(name, norad_id, line1, line2, epoch)
            self.db.execute(
                "INSERT INTO satellites(norad_id,name,rf_config_json) VALUES(?,?,?) "
                "ON CONFLICT(norad_id) DO UPDATE SET name=excluded.name",
                (norad_id, name, "{}"),
            )

    def load_persisted(self) -> None:
        rows = self.db.query_all(
            "SELECT t.id,t.norad_id,t.line1,t.line2,t.epoch,t.fetched_at,s.name "
            "FROM tle_snapshots t JOIN satellites s ON s.norad_id=t.norad_id "
            "WHERE t.id IN (SELECT MAX(id) FROM tle_snapshots GROUP BY norad_id)"
        )
        for row in rows:
            try:
                name = str(row["name"])
                satellite = EarthSatellite(row["line1"], row["line2"], name, self.ts)
                epoch = datetime.fromisoformat(str(row["epoch"]).replace("Z", "+00:00")).astimezone(timezone.utc)
                fetched = datetime.fromisoformat(str(row["fetched_at"]).replace("Z", "+00:00")).astimezone(timezone.utc)
            except (KeyError, ValueError, TypeError):
                continue
            self._satellites[name] = satellite
            self._snapshots[name] = TLESnapshot(int(row["id"]), int(row["norad_id"]), name, row["line1"], row["line2"], epoch, fetched)

    def _persist_snapshot(self, name: str, norad_id: int, line1: str, line2: str, epoch: datetime) -> TLESnapshot:
        fetched_at = utc_now()
        self.db.execute(
            "INSERT OR IGNORE INTO tle_snapshots(norad_id,line1,line2,epoch,fetched_at) VALUES(?,?,?,?,?)",
            (norad_id, line1, line2, epoch.isoformat(), fetched_at.isoformat()),
        )
        row = self.db.query_one(
            "SELECT id FROM tle_snapshots WHERE norad_id=? AND epoch=? ORDER BY id DESC LIMIT 1",
            (norad_id, epoch.isoformat()),
        )
        return TLESnapshot(row["id"] if row else None, norad_id, name, line1, line2, epoch, fetched_at)

    def register(self, name: str, norad_id: int, line1: str, line2: str) -> TLESnapshot:
        """Add or replace elements for one object and persist the snapshot.

        Used when seeding a fleet from a packaged element set; a later
        Celestrak refresh overwrites whatever is registered here.
        """
        key = name.strip()
        satellite = EarthSatellite(line1, line2, key, self.ts)
        raw_epoch = satellite.epoch.utc_datetime()
        epoch = raw_epoch.replace(tzinfo=timezone.utc) if raw_epoch.tzinfo is None else raw_epoch.astimezone(timezone.utc)
        self._satellites[key] = satellite
        snapshot = self._persist_snapshot(key, norad_id, line1, line2, epoch)
        self._snapshots[key] = snapshot
        self.db.execute(
            "INSERT INTO satellites(norad_id,name,rf_config_json) VALUES(?,?,?) ON CONFLICT(norad_id) DO UPDATE SET name=excluded.name",
            (norad_id, key, "{}"),
        )
        return snapshot

    def names(self, query: str | None = None, limit: int | None = None) -> list[str]:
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
            suggestions = [candidate for candidate in self.names() if key.lower() in candidate.lower() or candidate.lower() in key.lower()]
            detail = f"Unknown satellite '{key}'."
            if suggestions:
                detail += f" Did you mean: {', '.join(suggestions[:3])}?"
            raise KeyError(detail)
        return satellite

    def snapshot(self, name: str) -> TLESnapshot:
        return self._snapshots[name.strip()]

    def by_norad(self, norad_id: int) -> tuple[str, EarthSatellite] | None:
        for name, satellite in self._satellites.items():
            if int(getattr(satellite, "model", satellite).satnum) == int(norad_id):
                return name, satellite
        return None

    def refresh_from_celestrak(self, url: str = "https://celestrak.org/NORAD/elements/gp.php?GROUP=active&FORMAT=tle") -> int:
        """Best-effort refresh; existing snapshots remain valid on failure."""

        response = requests.get(url, timeout=10)
        response.raise_for_status()
        lines = [line.strip() for line in response.text.splitlines() if line.strip()]
        updated = 0
        for index in range(0, len(lines) - 2, 3):
            name, line1, line2 = lines[index : index + 3]
            if not line1.startswith("1 ") or not line2.startswith("2 "):
                continue
            try:
                satellite = EarthSatellite(line1, line2, name, self.ts)
                norad_id = int(satellite.model.satnum)
                raw_epoch = satellite.epoch.utc_datetime()
                epoch = raw_epoch.replace(tzinfo=timezone.utc) if raw_epoch.tzinfo is None else raw_epoch.astimezone(timezone.utc)
            except (ValueError, TypeError):
                continue
            self._satellites[name] = satellite
            self._snapshots[name] = self._persist_snapshot(name, norad_id, line1, line2, epoch)
            self.db.execute(
                "INSERT INTO satellites(norad_id,name,rf_config_json) VALUES(?,?,?) ON CONFLICT(norad_id) DO UPDATE SET name=excluded.name",
                (norad_id, name, "{}"),
            )
            updated += 1
        return updated

    def metadata(self, name: str) -> dict[str, Any]:
        snapshot = self.snapshot(name)
        return {
            "name": name,
            "norad_id": snapshot.norad_id,
            "epoch": snapshot.epoch.isoformat(),
            "age_hours": snapshot.age_hours,
            "fetched_at": snapshot.fetched_at.isoformat(),
            "hash": snapshot.content_hash,
        }
