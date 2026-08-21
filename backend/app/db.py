"""Small SQLite persistence layer for TLE snapshots and inference history."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS satellites (
    norad_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    rf_config_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS tle_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    norad_id INTEGER NOT NULL,
    line1 TEXT NOT NULL,
    line2 TEXT NOT NULL,
    epoch TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    UNIQUE(norad_id, epoch)
);
CREATE TABLE IF NOT EXISTS inference_history (
    id TEXT PRIMARY KEY,
    run_at TEXT NOT NULL,
    satellite TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inference_history_run_at ON inference_history(run_at);
CREATE TABLE IF NOT EXISTS inference_events (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    record_id TEXT,
    at TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inference_events_at ON inference_events(at);
CREATE TABLE IF NOT EXISTS weather_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id TEXT NOT NULL,
    issue_time TEXT NOT NULL,
    valid_time TEXT NOT NULL,
    features_json TEXT NOT NULL,
    UNIQUE(station_id, valid_time)
);
CREATE INDEX IF NOT EXISTS idx_weather_snapshots_valid_time ON weather_snapshots(valid_time);
CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    operator TEXT NOT NULL DEFAULT '',
    station_name TEXT NOT NULL DEFAULT '',
    station_lat REAL NOT NULL,
    station_lon REAL NOT NULL,
    station_elevation_m REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profile_satellites (
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    norad_id INTEGER NOT NULL REFERENCES satellites(norad_id) ON DELETE CASCADE,
    slot INTEGER NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    instrument TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (profile_id, norad_id)
);
CREATE INDEX IF NOT EXISTS idx_profile_satellites_profile ON profile_satellites(profile_id, slot);
CREATE TABLE IF NOT EXISTS profile_stations (
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    slot INTEGER NOT NULL,
    name TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    elevation_m REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (profile_id, slot)
);
CREATE INDEX IF NOT EXISTS idx_profile_stations_profile ON profile_stations(profile_id, slot);
"""


class Database:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.connect() as connection:
            cursor = connection.execute(sql, params)
            connection.commit()
            return int(cursor.lastrowid or 0)

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self.connect() as connection:
            return connection.execute(sql, params).fetchone()

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self.connect() as connection:
            return connection.execute(sql, params).fetchall()

    @staticmethod
    def dumps(value: Any) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
