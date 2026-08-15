"""SQLite persistence used by development and the capstone deployment.

The repository intentionally uses the stdlib sqlite3 module instead of adding
an ORM dependency.  Each operation gets its own short-lived connection, which
keeps FastAPI's worker threads safe and makes swapping the repository layer for
Postgres later straightforward.
"""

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
CREATE TABLE IF NOT EXISTS stations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    alt REAL NOT NULL DEFAULT 0,
    mask_json TEXT NOT NULL DEFAULT '{}',
    antennas INTEGER NOT NULL DEFAULT 1,
    setup_s INTEGER NOT NULL DEFAULT 0,
    teardown_s INTEGER NOT NULL DEFAULT 0,
    band TEXT NOT NULL DEFAULT 'X',
    satnogs_station_id INTEGER,
    reliability_score REAL NOT NULL DEFAULT 0.75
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
CREATE TABLE IF NOT EXISTS weather_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    station_id TEXT NOT NULL,
    issue_time TEXT NOT NULL,
    valid_time TEXT NOT NULL,
    features_json TEXT NOT NULL,
    UNIQUE(station_id, issue_time, valid_time)
);
CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    norad_id INTEGER NOT NULL,
    station_id TEXT NOT NULL,
    aos TEXT NOT NULL,
    los TEXT NOT NULL,
    max_el REAL NOT NULL,
    profile_json TEXT NOT NULL,
    nominal_capacity INTEGER NOT NULL DEFAULT 0,
    tle_snapshot_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_contacts_window ON contacts(aos, los);
CREATE TABLE IF NOT EXISTS capacity_forecasts (
    contact_id TEXT PRIMARY KEY,
    p10 INTEGER NOT NULL,
    p50 INTEGER NOT NULL,
    p90 INTEGER NOT NULL,
    p_outage REAL NOT NULL,
    model_version TEXT NOT NULL,
    issued_at TEXT NOT NULL,
    snr_source TEXT NOT NULL,
    drivers_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    satellite_norad INTEGER NOT NULL,
    size_bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    deadline TEXT NOT NULL,
    priority TEXT NOT NULL,
    required_confidence REAL NOT NULL,
    splittable INTEGER NOT NULL,
    progressive INTEGER NOT NULL,
    min_useful_fraction REAL NOT NULL,
    eligible_stations_json TEXT,
    state TEXT NOT NULL,
    delivered_bytes INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_products_deadline ON products(deadline);
CREATE TABLE IF NOT EXISTS plans (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    horizon_start TEXT NOT NULL,
    horizon_end TEXT NOT NULL,
    objective_value REAL NOT NULL,
    solver_status TEXT NOT NULL,
    certificate_json TEXT NOT NULL,
    confidence_json TEXT NOT NULL DEFAULT '{}',
    explanation_json TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    contact_id TEXT NOT NULL,
    committed INTEGER NOT NULL DEFAULT 0,
    flex INTEGER NOT NULL DEFAULT 0,
    role TEXT NOT NULL DEFAULT 'primary',
    order_index INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_allocations_plan ON allocations(plan_id);
CREATE TABLE IF NOT EXISTS commitments (
    id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL,
    plan_id TEXT NOT NULL,
    promised_by TEXT NOT NULL,
    promised_confidence REAL NOT NULL,
    current_confidence REAL NOT NULL,
    contact_chain_json TEXT NOT NULL,
    status TEXT NOT NULL,
    prev_hash TEXT NOT NULL DEFAULT '',
    event_hash TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_commitments_status ON commitments(status);
CREATE TABLE IF NOT EXISTS commitment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    commitment_id TEXT NOT NULL,
    at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    hash TEXT NOT NULL,
    prev_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS snr_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    norad_id INTEGER NOT NULL,
    satnogs_obs_id TEXT,
    station_id TEXT NOT NULL,
    t TEXT NOT NULL,
    signal_db REAL NOT NULL,
    noise_db REAL NOT NULL,
    snr_db REAL NOT NULL,
    freq_hz REAL NOT NULL,
    elevation_deg REAL NOT NULL DEFAULT 0,
    azimuth_deg REAL NOT NULL DEFAULT 0,
    quality_flag TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'SatNOGS observation',
    pass_id TEXT,
    transmitter_type TEXT,
    extraction_source TEXT,
    carrier_detect_fraction REAL,
    tle_age_hours REAL,
    quality_detail TEXT,
    noise_std_db REAL,
    peak_offset INTEGER,
    observation_status TEXT
);
CREATE INDEX IF NOT EXISTS idx_snr_lookup ON snr_observations(norad_id, station_id, t);
CREATE TABLE IF NOT EXISTS observation_statuses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    norad_id INTEGER NOT NULL,
    satnogs_obs_id TEXT UNIQUE,
    station_id TEXT NOT NULL,
    t TEXT NOT NULL,
    status TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'SatNOGS observation',
    diagnostics_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_observation_status_lookup ON observation_statuses(norad_id, station_id, t);
CREATE TABLE IF NOT EXISTS pass_results (
    contact_id TEXT PRIMARY KEY,
    actual_bytes INTEGER NOT NULL,
    actual_snr_series TEXT NOT NULL DEFAULT '[]',
    predicted_p50 INTEGER NOT NULL DEFAULT 0,
    residual REAL NOT NULL DEFAULT 0,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_versions (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    trained_at TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    artifact_path TEXT
);
CREATE TABLE IF NOT EXISTS domain_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    type TEXT NOT NULL,
    payload_json TEXT NOT NULL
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
            # Existing capstone databases predate the dataset strategy.  Keep
            # their raw rows and add only nullable metadata columns.
            existing = {str(row[1]) for row in connection.execute("PRAGMA table_info(snr_observations)").fetchall()}
            optional_columns = {
                "pass_id": "TEXT",
                "transmitter_type": "TEXT",
                "extraction_source": "TEXT",
                "carrier_detect_fraction": "REAL",
                "tle_age_hours": "REAL",
                "quality_detail": "TEXT",
                "noise_std_db": "REAL",
                "peak_offset": "INTEGER",
                "observation_status": "TEXT",
            }
            for column, sql_type in optional_columns.items():
                if column not in existing:
                    connection.execute(f"ALTER TABLE snr_observations ADD COLUMN {column} {sql_type}")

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

    def executemany(self, sql: str, rows: list[tuple[Any, ...]]) -> None:
        with self.connect() as connection:
            connection.executemany(sql, rows)
            connection.commit()

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
        with self.connect() as connection:
            return connection.execute(sql, params).fetchone()

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
        with self.connect() as connection:
            return connection.execute(sql, params).fetchall()

    def json_query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(row) for row in self.query_all(sql, params)]

    @staticmethod
    def dumps(value: Any) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
