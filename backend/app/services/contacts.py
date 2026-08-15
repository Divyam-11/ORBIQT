"""Contact discovery, access-window profiles, and station configuration."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from skyfield.api import Topos

from ..config import LinkBudgetConfig, Settings
from ..db import Database
from ..domain.models import Contact, GeometrySample
from ..ingest.tle import TLEStore
from ..utils import parse_datetime, stable_id, utc_now
from .linkbudget import capacity_from_profile


DEFAULT_STATIONS: tuple[dict[str, Any], ...] = (
    {
        "id": "patiala",
        "name": "Patiala",
        "lat": 30.3398,
        "lon": 76.3869,
        "alt": 250.0,
        "mask": {"min_elevation_deg": 10.0},
        "antennas": 1,
        "setup_s": 30,
        "teardown_s": 30,
        "band": "X",
        "satnogs_station_id": 1001,
        "reliability_score": 0.82,
    },
    {
        "id": "bengaluru",
        "name": "Bengaluru",
        "lat": 12.9716,
        "lon": 77.5946,
        "alt": 920.0,
        "mask": {"min_elevation_deg": 10.0},
        "antennas": 1,
        "setup_s": 30,
        "teardown_s": 30,
        "band": "X",
        "satnogs_station_id": 1002,
        "reliability_score": 0.78,
    },
    {
        "id": "hyderabad",
        "name": "Hyderabad",
        "lat": 17.3850,
        "lon": 78.4867,
        "alt": 505.0,
        "mask": {"min_elevation_deg": 10.0},
        "antennas": 1,
        "setup_s": 30,
        "teardown_s": 30,
        "band": "X",
        "satnogs_station_id": 1003,
        "reliability_score": 0.75,
    },
)


class ContactService:
    def __init__(self, db: Database, tle_store: TLEStore, settings: Settings) -> None:
        self.db = db
        self.tle_store = tle_store
        self.settings = settings
        self._seed_stations()

    def _seed_stations(self) -> None:
        for station in DEFAULT_STATIONS:
            self.db.execute(
                "INSERT INTO stations(id,name,lat,lon,alt,mask_json,antennas,setup_s,teardown_s,band,satnogs_station_id,reliability_score) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name",
                (
                    station["id"],
                    station["name"],
                    station["lat"],
                    station["lon"],
                    station["alt"],
                    self.db.dumps(station["mask"]),
                    station["antennas"],
                    station["setup_s"],
                    station["teardown_s"],
                    station["band"],
                    station["satnogs_station_id"],
                    station["reliability_score"],
                ),
            )

    def stations(self, ids: Iterable[str] | None = None) -> list[dict[str, Any]]:
        if ids:
            selected = {str(item).strip().lower() for item in ids if str(item).strip()}
            rows = self.db.query_all("SELECT * FROM stations ORDER BY name")
            return [self._station_dict(row) for row in rows if str(row["id"]).lower() in selected or str(row["name"]).lower() in selected]
        return [self._station_dict(row) for row in self.db.query_all("SELECT * FROM stations ORDER BY name")]

    @staticmethod
    def _station_dict(row: Any) -> dict[str, Any]:
        import json

        try:
            mask = json.loads(row["mask_json"] or "{}")
        except (TypeError, ValueError):
            mask = {}
        return {
            "id": row["id"],
            "name": row["name"],
            "lat": float(row["lat"]),
            "lon": float(row["lon"]),
            "alt": float(row["alt"]),
            "mask": mask,
            "antennas": int(row["antennas"]),
            "setup_s": int(row["setup_s"]),
            "teardown_s": int(row["teardown_s"]),
            "band": row["band"],
            "satnogs_station_id": row["satnogs_station_id"],
            "reliability_score": float(row["reliability_score"]),
        }

    def get_station(self, station_id: str) -> dict[str, Any]:
        row = self.db.query_one("SELECT * FROM stations WHERE id=? OR lower(name)=lower(?)", (station_id, station_id))
        if row is None:
            raise KeyError(f"Unknown station '{station_id}'.")
        return self._station_dict(row)

    def generate(
        self,
        start: datetime,
        end: datetime,
        satellite_names: Iterable[str] | None = None,
        station_ids: Iterable[str] | None = None,
    ) -> list[Contact]:
        start = parse_datetime(start)
        end = parse_datetime(end)
        if end <= start:
            raise ValueError("contact horizon end must be after start")
        names = list(satellite_names or self.tle_store.names(limit=3))
        stations = self.stations(station_ids)
        contacts: list[Contact] = []
        for name in names:
            satellite = self.tle_store.get(name)
            snapshot = self.tle_store.snapshot(name)
            for station in stations:
                contacts.extend(self._find_contacts(name, satellite, snapshot.id, station, start, end))
        return contacts

    def _find_contacts(
        self,
        satellite_name: str,
        satellite: Any,
        tle_snapshot_id: int | None,
        station: dict[str, Any],
        start: datetime,
        end: datetime,
    ) -> list[Contact]:
        ground_station = Topos(
            latitude_degrees=station["lat"],
            longitude_degrees=station["lon"],
            elevation_m=station["alt"],
        )
        ts = self.tle_store.ts
        start_ts = ts.utc(start.year, start.month, start.day, start.hour, start.minute, start.second)
        end_ts = ts.utc(end.year, end.month, end.day, end.hour, end.minute, end.second)
        try:
            times, events = satellite.find_events(
                ground_station,
                start_ts,
                end_ts,
                altitude_degrees=max(self.settings.contact_min_elevation_deg, station["mask"].get("min_elevation_deg", 10.0)),
            )
        except (ValueError, RuntimeError):
            return []
        result: list[Contact] = []
        aos: datetime | None = None
        for sky_time, event in zip(times, events):
            current = parse_datetime(sky_time.utc_datetime())
            if int(event) == 0:
                aos = current
            elif int(event) == 2 and aos is not None:
                los = current
                if los > aos:
                    contact = self._build_contact(satellite_name, satellite, tle_snapshot_id, station, aos, los, ground_station)
                    result.append(contact)
                aos = None
        return result

    def _build_contact(
        self,
        satellite_name: str,
        satellite: Any,
        tle_snapshot_id: int | None,
        station: dict[str, Any],
        aos: datetime,
        los: datetime,
        ground_station: Any,
    ) -> Contact:
        sample_step = self.settings.contact_sample_seconds
        timestamps: list[datetime] = []
        cursor = aos
        while cursor < los:
            timestamps.append(cursor)
            cursor += timedelta(seconds=sample_step)
        timestamps.append(los)
        profile: list[GeometrySample] = []
        ts = self.tle_store.ts
        for timestamp in timestamps:
            sky_time = ts.utc(timestamp.year, timestamp.month, timestamp.day, timestamp.hour, timestamp.minute, timestamp.second)
            topocentric = (satellite - ground_station).at(sky_time)
            alt, az, distance = topocentric.altaz()
            profile.append(
                GeometrySample(
                    timestamp=timestamp,
                    elevation_deg=float(alt.degrees),
                    azimuth_deg=float(az.degrees),
                    slant_range_km=float(distance.km),
                )
            )
        max_elevation = max((sample.elevation_deg for sample in profile), default=0.0)
        config = LinkBudgetConfig(
            lat=station["lat"],
            lon=station["lon"],
            elevation_m=station["alt"],
            satellite_name=satellite_name,
        )
        profile_dict = [sample.to_dict() for sample in profile]
        nominal_capacity, _ = capacity_from_profile(profile_dict, config, self.settings)
        contact_id = stable_id("CT", satellite.model.satnum, station["id"], aos.isoformat(), los.isoformat())
        contact = Contact(
            id=contact_id,
            satellite_norad=int(satellite.model.satnum),
            station_id=station["id"],
            aos=aos,
            los=los,
            max_elevation_deg=max_elevation,
            profile=profile,
            nominal_capacity_bytes=nominal_capacity,
            tle_snapshot_id=tle_snapshot_id,
        )
        self.persist(contact)
        return contact

    def persist(self, contact: Contact) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO contacts(id,norad_id,station_id,aos,los,max_el,profile_json,nominal_capacity,tle_snapshot_id) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                contact.id,
                contact.satellite_norad,
                contact.station_id,
                contact.aos.isoformat(),
                contact.los.isoformat(),
                contact.max_elevation_deg,
                self.db.dumps([sample.to_dict() for sample in contact.profile]),
                contact.nominal_capacity_bytes,
                contact.tle_snapshot_id,
            ),
        )

    def get(self, contact_id: str) -> Contact | None:
        import json

        row = self.db.query_one("SELECT * FROM contacts WHERE id=?", (contact_id,))
        if row is None:
            return None
        profile_data = json.loads(row["profile_json"] or "[]")
        profile = [
            GeometrySample(
                timestamp=parse_datetime(item["timestamp"]),
                elevation_deg=float(item["elevation_deg"]),
                azimuth_deg=float(item.get("azimuth_deg", 0.0)),
                slant_range_km=float(item.get("slant_range_km", 0.0)),
                range_rate_km_s=float(item.get("range_rate_km_s", 0.0)),
            )
            for item in profile_data
        ]
        return Contact(
            id=row["id"],
            satellite_norad=int(row["norad_id"]),
            station_id=row["station_id"],
            aos=parse_datetime(row["aos"]),
            los=parse_datetime(row["los"]),
            max_elevation_deg=float(row["max_el"]),
            profile=profile,
            nominal_capacity_bytes=int(row["nominal_capacity"]),
            tle_snapshot_id=row["tle_snapshot_id"],
        )

    def list(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        satellite_norads: Iterable[int] | None = None,
        station_ids: Iterable[str] | None = None,
    ) -> list[Contact]:
        clauses: list[str] = []
        params: list[Any] = []
        if start:
            clauses.append("los >= ?")
            params.append(parse_datetime(start).isoformat())
        if end:
            clauses.append("aos <= ?")
            params.append(parse_datetime(end).isoformat())
        if satellite_norads:
            values = [int(item) for item in satellite_norads]
            clauses.append(f"norad_id IN ({','.join('?' for _ in values)})")
            params.extend(values)
        if station_ids:
            values = [str(item) for item in station_ids]
            clauses.append(f"station_id IN ({','.join('?' for _ in values)})")
            params.extend(values)
        sql = "SELECT id FROM contacts"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY aos"
        return [contact for row in self.db.query_all(sql, tuple(params)) if (contact := self.get(row["id"])) is not None]

    def ensure_horizon(
        self,
        start: datetime,
        end: datetime,
        satellite_names: Iterable[str] | None = None,
        station_ids: Iterable[str] | None = None,
    ) -> list[Contact]:
        existing = self.list(start, end, station_ids=station_ids)
        wanted_norads: set[int] | None = None
        if satellite_names:
            wanted_norads = {self.tle_store.snapshot(name).norad_id for name in satellite_names}
            existing = [contact for contact in existing if contact.satellite_norad in wanted_norads]
        requested_stations = set(station_ids or [])
        existing_station_ids = {contact.station_id for contact in existing}
        existing_norads = {contact.satellite_norad for contact in existing}
        if (
            not existing
            or (wanted_norads is not None and not wanted_norads.issubset(existing_norads))
            or (requested_stations and not requested_stations.issubset(existing_station_ids))
        ):
            generated = self.generate(start, end, satellite_names, station_ids)
            by_id = {contact.id: contact for contact in existing}
            by_id.update({contact.id: contact for contact in generated})
            existing = sorted(by_id.values(), key=lambda contact: contact.aos)
        return existing

    def station_response(self) -> list[dict[str, Any]]:
        return self.stations()
