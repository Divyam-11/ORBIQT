"""Operator profiles and the satellite fleets attached to them.

A profile owns a ground station and an ordered set of satellites. The CPSS
scheduling page reports its results per named spacecraft, so the fleet is the
unit that scheduling runs are scoped to.

Seeding is idempotent: the seed document is the source of truth for roster
membership, while the TLE elements it carries are treated as a starting
snapshot that the regular Celestrak refresh path may supersede.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..db import Database
from ..ingest.tle import TLEStore
from ..utils import utc_now


@dataclass(frozen=True)
class FleetSatellite:
    norad_id: int
    name: str
    slot: int
    role: str
    instrument: str


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    operator: str
    station_name: str
    station_lat: float
    station_lon: float
    station_elevation_m: float
    satellites: tuple[FleetSatellite, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "operator": self.operator,
            "station": {
                "name": self.station_name,
                "lat": self.station_lat,
                "lon": self.station_lon,
                "elevation_m": self.station_elevation_m,
            },
            "satellites": [
                {
                    "norad_id": satellite.norad_id,
                    "name": satellite.name,
                    "slot": satellite.slot,
                    "role": satellite.role,
                    "instrument": satellite.instrument,
                }
                for satellite in self.satellites
            ],
        }


class ProfileStore:
    """Reads and seeds operator profiles and their satellite fleets."""

    def __init__(self, db: Database, tle_store: TLEStore) -> None:
        self.db = db
        self.tle_store = tle_store

    # ── seeding ──────────────────────────────────────────────────────────
    def seed_from_file(self, seed_path: str | Path) -> str | None:
        """Seed a profile and fleet from a seed document.

        Returns the seeded profile id, or None when the document is absent or
        unusable. Seeding never raises: a missing seed degrades the CPSS page,
        it must not prevent the rest of the API from starting.
        """
        path = Path(seed_path)
        if not path.is_file():
            return None
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

        profile = document.get("profile")
        satellites = document.get("satellites")
        if not isinstance(profile, dict) or not isinstance(satellites, list) or not satellites:
            return None

        profile_id = str(profile.get("id") or "").strip()
        if not profile_id:
            return None

        self.db.execute(
            "INSERT INTO profiles(id,name,operator,station_name,station_lat,station_lon,"
            "station_elevation_m,created_at) VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name, operator=excluded.operator, "
            "station_name=excluded.station_name, station_lat=excluded.station_lat, "
            "station_lon=excluded.station_lon, station_elevation_m=excluded.station_elevation_m",
            (
                profile_id,
                str(profile.get("name") or profile_id),
                str(profile.get("operator") or ""),
                str(profile.get("station_name") or ""),
                float(profile.get("station_lat", 0.0)),
                float(profile.get("station_lon", 0.0)),
                float(profile.get("station_elevation_m", 0.0)),
                utc_now().isoformat(),
            ),
        )

        seeded = 0
        for slot, entry in enumerate(satellites):
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip()
            line1 = str(entry.get("line1") or "").strip()
            line2 = str(entry.get("line2") or "").strip()
            if not name or not line1 or not line2:
                continue
            try:
                norad_id = int(entry.get("norad_id") or int(line1[2:7]))
            except (TypeError, ValueError):
                continue

            if not self._register_elements(name, norad_id, line1, line2):
                continue

            self.db.execute(
                "INSERT INTO profile_satellites(profile_id,norad_id,slot,role,instrument) "
                "VALUES(?,?,?,?,?) ON CONFLICT(profile_id,norad_id) DO UPDATE SET "
                "slot=excluded.slot, role=excluded.role, instrument=excluded.instrument",
                (
                    profile_id,
                    norad_id,
                    slot,
                    str(entry.get("role") or ""),
                    str(entry.get("instrument") or ""),
                ),
            )
            seeded += 1

        return profile_id if seeded else None

    def _register_elements(self, name: str, norad_id: int, line1: str, line2: str) -> bool:
        """Make a satellite known to the catalogue and the TLE store."""
        try:
            self.db.execute(
                "INSERT INTO satellites(norad_id,name,rf_config_json) VALUES(?,?,?) "
                "ON CONFLICT(norad_id) DO UPDATE SET name=excluded.name",
                (norad_id, name, "{}"),
            )
        except Exception:
            return False

        # Only inject elements when the store has nothing newer for this object;
        # a live Celestrak refresh must win over the packaged snapshot.
        if name in self.tle_store.names():
            return True
        try:
            self.tle_store.register(name, norad_id, line1, line2)
        except Exception:
            return False
        return True

    # ── reads ────────────────────────────────────────────────────────────
    def get(self, profile_id: str) -> Profile | None:
        row = self.db.query_one(
            "SELECT id,name,operator,station_name,station_lat,station_lon,station_elevation_m "
            "FROM profiles WHERE id=?",
            (profile_id,),
        )
        if row is None:
            return None
        satellite_rows = self.db.query_all(
            "SELECT ps.norad_id, ps.slot, ps.role, ps.instrument, s.name "
            "FROM profile_satellites ps JOIN satellites s ON s.norad_id=ps.norad_id "
            "WHERE ps.profile_id=? ORDER BY ps.slot ASC",
            (profile_id,),
        )
        satellites = tuple(
            FleetSatellite(
                norad_id=int(entry["norad_id"]),
                name=str(entry["name"]),
                slot=int(entry["slot"]),
                role=str(entry["role"] or ""),
                instrument=str(entry["instrument"] or ""),
            )
            for entry in satellite_rows
        )
        return Profile(
            id=str(row["id"]),
            name=str(row["name"]),
            operator=str(row["operator"] or ""),
            station_name=str(row["station_name"] or ""),
            station_lat=float(row["station_lat"]),
            station_lon=float(row["station_lon"]),
            station_elevation_m=float(row["station_elevation_m"]),
            satellites=satellites,
        )

    def list_ids(self) -> list[str]:
        rows = self.db.query_all("SELECT id FROM profiles ORDER BY created_at ASC, id ASC")
        return [str(row["id"]) for row in rows]


def seeded_at(seed_path: str | Path) -> datetime | None:
    """Best-effort read of when the seed document was generated."""
    path = Path(seed_path)
    if not path.is_file():
        return None
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        raw = str(document.get("generated_at") or "")
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (OSError, ValueError):
        return None
