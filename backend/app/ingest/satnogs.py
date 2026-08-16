"""SatNOGS observation harvest and waterfall SNR extraction.

The client accepts both known SatNOGS filter spellings and records the source
of every derived sample.  Network harvest is opt-in at the API boundary; the
parser itself is pure and can be tested with a fixture or a numpy matrix.
"""

from __future__ import annotations

import io
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

import numpy as np
import requests

from ..db import Database
from ..domain.models import SNRObservation
from ..utils import parse_datetime, utc_now


SEARCH_BINS = 4
GUARD_BINS = 2


def freq_to_bin(frequency_hz: float, bin_hz: float) -> int:
    return int(round(float(frequency_hz) / max(1e-9, float(bin_hz))))


def extract_snr_series(
    waterfall: Iterable[Iterable[float]],
    expected_freq_hz: float,
    doppler_track_hz: Iterable[float],
    bin_hz: float,
    search_bins: int = SEARCH_BINS,
    guard_bins: int = GUARD_BINS,
    min_snr_db: float = 3.0,
) -> list[dict[str, Any]]:
    """Extract carrier-minus-median-noise SNR with auditable quality flags."""

    matrix = np.asarray(list(waterfall), dtype=float)
    track = list(doppler_track_hz)
    if matrix.ndim != 2:
        raise ValueError("waterfall must be a two-dimensional array")
    result: list[dict[str, Any]] = []
    previous_noise: float | None = None
    for index, row in enumerate(matrix):
        doppler = track[index] if index < len(track) else 0.0
        centre = freq_to_bin(expected_freq_hz + doppler, bin_hz)
        left = max(0, centre - search_bins)
        right = min(len(row), centre + search_bins + 1)
        if left >= right:
            result.append({"t": index, "signal_db": 0.0, "noise_db": 0.0, "snr_db": 0.0, "quality_flag": "out_of_range"})
            continue
        search = row[left:right]
        peak_offset = int(np.argmax(search))
        signal_db = float(np.max(search))
        guard_left = max(0, left + peak_offset - guard_bins)
        guard_right = min(len(row), left + peak_offset + guard_bins + 1)
        noise_values = np.concatenate((row[:guard_left], row[guard_right:]))
        noise_db = float(np.median(noise_values)) if noise_values.size else float(np.median(row))
        snr_db = signal_db - noise_db
        quality = "good"
        if snr_db < min_snr_db:
            quality = "below_detection"
        elif peak_offset in {0, len(search) - 1}:
            quality = "edge_peak"
        elif previous_noise is not None and abs(noise_db - previous_noise) > 4.0:
            quality = "interference_burst"
        previous_noise = noise_db
        result.append(
            {
                "t": index,
                "signal_db": signal_db,
                "noise_db": noise_db,
                "snr_db": snr_db,
                "quality_flag": quality,
            }
        )
    return result


class SatNOGSHarvester:
    def __init__(self, db: Database, base_url: str = "https://network.satnogs.org/api") -> None:
        self.db = db
        self.base_url = base_url.rstrip("/")

    def harvest(
        self,
        norad_id: int = 25544,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 25,
        station_id: str | None = None,
    ) -> dict[str, Any]:
        end = end or utc_now()
        start = start or end - timedelta(days=7)
        if start >= end:
            raise ValueError("SatNOGS harvest start must be earlier than end.")
        params_options = [
            {"norad_cat_id": norad_id, "status": "good", "start": start.isoformat(), "end": end.isoformat()},
            {"satellite__norad_cat_id": norad_id, "status": "good", "start": start.isoformat(), "end": end.isoformat()},
        ]
        payload: list[dict[str, Any]] = []
        last_error: str | None = None
        for params in params_options:
            try:
                response = requests.get(f"{self.base_url}/observations/", params={**params, "page_size": limit}, timeout=10)
                response.raise_for_status()
                decoded = response.json()
                payload = decoded if isinstance(decoded, list) else decoded.get("results", [])
                break
            except (requests.RequestException, ValueError, AttributeError) as error:
                last_error = str(error)
        if not payload:
            return {"processed": 0, "inserted": 0, "source": "SatNOGS", "error": last_error or "No observations returned."}
        inserted = 0
        for observation in payload[: max(1, min(limit, 200))]:
            if station_id and str(observation.get("ground_station", observation.get("station_id", ""))) != str(station_id):
                continue
            inserted += self._persist_observation(observation, norad_id)
            time.sleep(0.05)
        return {"processed": len(payload), "inserted": inserted, "source": "SatNOGS"}

    def harvest_payload(
        self,
        observations: Iterable[dict[str, Any]],
        norad_id: int | None = None,
        station_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist fixture/API payloads without making a network request."""

        processed = 0
        inserted = 0
        for observation in observations:
            processed += 1
            current_norad = int(norad_id or observation.get("satellite_norad", observation.get("norad_id", 25544)))
            current_station = observation.get("ground_station", observation.get("station_id", ""))
            current_station_id = str(current_station.get("id", "") if isinstance(current_station, dict) else current_station)
            if station_id and current_station_id != str(station_id):
                continue
            inserted += self._persist_observation(observation, current_norad)
        return {"processed": processed, "inserted": inserted, "source": "fixture_or_payload"}

    def extract_artifacts(self, observation: dict[str, Any]) -> Any:
        """Expose the offline parser for harvest jobs and fixture tests."""

        from .artifacts import extract_observation_artifacts

        return extract_observation_artifacts(observation)

    def _persist_observation(self, observation: dict[str, Any], norad_id: int) -> int:
        obs_id = observation.get("id") or observation.get("observation_id")
        station = observation.get("ground_station", observation.get("station_id", "unknown"))
        station_id = str(station.get("id", station) if isinstance(station, dict) else station)
        timestamp_value = observation.get("start", observation.get("timestamp", utc_now().isoformat()))
        timestamp = parse_datetime(timestamp_value)
        samples = observation.get("samples") or observation.get("time_bins")
        if not isinstance(samples, list):
            samples = []
        if not samples and any(key in observation for key in ("raw_waterfall", "waterfall_raw", "waterfall_matrix", "waterfall", "audio_bytes", "waterfall_png", "waterfall_url")):
            try:
                samples = self.extract_artifacts(observation).samples
            except (ValueError, TypeError, requests.RequestException):
                samples = []
        if not samples:
            if any(key in observation for key in ("snr_db", "measured_snr_db", "signal_db")):
                samples = [observation]
            else:
                self.db.execute(
                    "INSERT OR IGNORE INTO observation_statuses(norad_id,satnogs_obs_id,station_id,t,status,source,diagnostics_json) VALUES(?,?,?,?,?,?,?)",
                    (
                        norad_id,
                        str(obs_id) if obs_id is not None else None,
                        station_id,
                        timestamp.isoformat(),
                        str(observation.get("status", observation.get("vetted_status", "unknown"))),
                        "SatNOGS observation",
                        self.db.dumps({"artifact_status": "status_only", "observation": observation.get("id", obs_id)}),
                    ),
                )
                return 0
        frequency = float(observation.get("observation_frequency", observation.get("frequency", observation.get("freq_hz", 145800000.0))))
        if frequency < 1e6:
            frequency *= 1e6
        inserted = 0
        interval = float(observation.get("sample_interval_seconds", 1.0) or 1.0)
        for index, sample in enumerate(samples):
            sample = sample if isinstance(sample, dict) else {}
            sample_timestamp = sample.get("timestamp", sample.get("t"))
            try:
                current_timestamp = parse_datetime(sample_timestamp) if sample_timestamp is not None and not isinstance(sample_timestamp, (int, float)) else timestamp
            except (TypeError, ValueError):
                current_timestamp = timestamp
            if sample_timestamp is None or isinstance(sample_timestamp, (int, float)):
                current_timestamp = timestamp + timedelta(seconds=index * interval)
            snr = sample.get("snr_db", sample.get("measured_snr_db", observation.get("snr_db")))
            signal = sample.get("signal_db", observation.get("signal_db"))
            noise = sample.get("noise_db", sample.get("noise_floor_db", observation.get("noise_db", observation.get("noise_floor_db"))))
            if snr is None and signal is not None and noise is not None:
                snr = float(signal) - float(noise)
            if snr is None:
                continue
            signal = float(signal if signal is not None else float(snr) - 10.0)
            noise = float(noise if noise is not None else signal - float(snr))
            sample_obs_id = f"{obs_id}:{index}" if obs_id is not None and len(samples) > 1 else (str(obs_id) if obs_id is not None else None)
            existing = self.db.query_one("SELECT id FROM snr_observations WHERE satnogs_obs_id=?", (sample_obs_id,)) if sample_obs_id is not None else None
            if existing:
                continue
            snr_value = float(snr)
            quality = str(sample.get("quality_flag", "good" if snr_value >= 3.0 else "below_detection"))
            extraction_source = str(sample.get("extraction_source", observation.get("extraction_source", "SatNOGS observation")))
            self.db.execute(
                "INSERT INTO snr_observations(norad_id,satnogs_obs_id,station_id,t,signal_db,noise_db,snr_db,freq_hz,elevation_deg,azimuth_deg,quality_flag,source,pass_id,transmitter_type,extraction_source,carrier_detect_fraction,tle_age_hours,quality_detail,noise_std_db,peak_offset,observation_status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    norad_id,
                    sample_obs_id,
                    station_id,
                    current_timestamp.isoformat(),
                    signal,
                    noise,
                    snr_value,
                    float(sample.get("frequency_hz", frequency) or frequency),
                    float(sample.get("elevation", sample.get("elevation_deg", observation.get("elevation", observation.get("elevation_deg", 0.0)))) or 0.0),
                    float(sample.get("azimuth", sample.get("azimuth_deg", observation.get("azimuth", observation.get("azimuth_deg", 0.0)))) or 0.0),
                    quality,
                    "SatNOGS observation",
                    observation.get("pass_id"),
                    observation.get("transmitter_type"),
                    extraction_source,
                    sample.get("carrier_detect_fraction"),
                    sample.get("tle_age_hours"),
                    self.db.dumps({"observation_status": observation.get("status"), "artifact_diagnostics": observation.get("artifact_diagnostics")}),
                    sample.get("noise_std_db"),
                    sample.get("peak_offset"),
                    observation.get("status"),
                ),
            )
            inserted += 1
        return inserted
