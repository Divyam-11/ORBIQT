"""Capacity forecasts from physics plus optional measured-SNR calibration."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from ..config import LinkBudgetConfig, Settings
from ..db import Database
from ..domain.models import CapacityForecast, Contact
from ..utils import parse_datetime, utc_now
from .contacts import ContactService
from .linkbudget import capacity_from_profile, select_modcod
from .weather import WeatherService
from ..ml.serving import ResidualModelBundle


class CapacityForecaster:
    def __init__(self, db: Database, contacts: ContactService, weather: WeatherService, settings: Settings) -> None:
        self.db = db
        self.contacts = contacts
        self.weather = weather
        self.settings = settings
        self.residual_model = ResidualModelBundle.load(settings.snr_model_dir) if settings.snr_model_dir else None

    @property
    def model_version(self) -> str:
        return self.residual_model.model_version if self.residual_model else "physics-bridge-v1"

    def model_info(self) -> dict[str, Any]:
        if self.residual_model:
            return self.residual_model.info()
        return {"loaded": False, "model_version": "physics-bridge-v1", "backend": "physics", "quantiles": [], "artifact_dir": None}

    def forecast(self, contact: Contact, force_refresh: bool = False) -> CapacityForecast:
        if not force_refresh:
            cached = self._load(contact.id)
            if cached is not None and (self.residual_model is None or cached.model_version == self.model_version):
                return cached
        station = self.contacts.get_station(contact.station_id)
        satellite = self.contacts.tle_store.by_norad(contact.satellite_norad)
        satellite_name = satellite[0] if satellite else str(contact.satellite_norad)
        config = LinkBudgetConfig(
            lat=station["lat"],
            lon=station["lon"],
            elevation_m=station["alt"],
            satellite_name=satellite_name,
        )
        weather: dict[str, dict[str, float]] = {}
        rain_values: list[float] = []
        for sample in contact.profile:
            snapshot = self.weather.snapshot_for(station, sample.timestamp)
            weather[sample.timestamp.isoformat()] = snapshot
            rain_values.append(float(snapshot.get("rain_rate_mmh", 0.0)))
        nominal, enriched = capacity_from_profile(
            [sample.to_dict() for sample in contact.profile],
            config,
            self.settings,
            weather,
        )
        measured = self._measured_stats(contact)
        source = "physics_only"
        model_version = "physics-bridge-v1"
        if self.residual_model is not None:
            p10, p50, p90, residual_drivers = self._quantile_capacity(contact, station, enriched, weather)
            source = "d1_quantile_model"
            model_version = self.model_version
            uncertainty = (p90 - p10) / max(1.0, float(p50))
            outage = min(0.99, max(0.02, 0.04 + (0.03 if p10 == 0 else 0.0)))
            drivers = self._drivers(contact, station, rain_values, p50 - nominal, source) + residual_drivers
        else:
            p50_factor = 1.0
            if measured is not None and contact.satellite_norad == 25544:
                # The measured SNR pipeline is deliberately a residual
                # correction, never a replacement for the deterministic
                # physics bridge.
                residual_db = measured["median_snr_db"] - self._median_predicted_snr(enriched)
                p50_factor = min(1.15, max(0.75, 10 ** (residual_db / 10.0)))
                source = "measured_calibrated"
                model_version = "snr-residual-baseline-v1"
            p50 = max(0, int(round(nominal * p50_factor)))
            uncertainty = min(0.55, max(0.18, 0.22 + (sum(rain_values) / max(1, len(rain_values))) * 0.025))
            p10 = max(0, int(round(p50 * (1.0 - uncertainty))))
            p90 = max(p50, int(round(p50 * (1.0 + uncertainty * 1.25))))
            outage = min(0.2, max(0.02, 0.04 + uncertainty * 0.03 + (0.02 if station["reliability_score"] < 0.8 else 0.0)))
            drivers = self._drivers(contact, station, rain_values, p50 - nominal, source)
        forecast = CapacityForecast(
            contact_id=contact.id,
            p10_bytes=p10,
            p50_bytes=p50,
            p90_bytes=p90,
            outage_probability=outage,
            model_version=model_version,
            issued_at=utc_now(),
            snr_source=source,
            drivers=drivers,
        )
        self._persist(forecast)
        return forecast

    @staticmethod
    def _median_predicted_snr(enriched: list[dict[str, Any]]) -> float:
        values = [float(item.get("snr_db")) for item in enriched if item.get("snr_db") is not None]
        if not values:
            return 0.0
        values.sort()
        return values[len(values) // 2]

    def _quantile_capacity(
        self,
        contact: Contact,
        station: dict[str, Any],
        enriched: list[dict[str, Any]],
        weather: dict[str, dict[str, float]],
    ) -> tuple[int, int, int, list[dict[str, Any]]]:
        """Apply the trained D1 residual heads to the physics profile."""

        if self.residual_model is None or not enriched:
            return 0, 0, 0, []
        timestamps = [parse_datetime(str(item.get("timestamp"))) for item in enriched]
        elevations = [float(item.get("elevation_deg", 0.0) or 0.0) for item in enriched]
        station_count_row = self.db.query_one("SELECT COUNT(*) AS count FROM snr_observations WHERE station_id=?", (contact.station_id,))
        station_count = int(station_count_row["count"] or 0) if station_count_row else 0
        satellite_frequency = 145800000.0 if contact.satellite_norad == 25544 else 137100000.0
        ascending = bool(elevations[-1] >= elevations[0]) if len(elevations) > 1 else True
        rows: list[dict[str, Any]] = []
        for item, timestamp in zip(enriched, timestamps):
            snapshot = weather.get(str(item.get("timestamp")), {})
            rows.append({
                "elevation_deg_median": float(item.get("elevation_deg", 0.0) or 0.0),
                "azimuth_deg_median": float(item.get("azimuth_deg", 0.0) or 0.0),
                "slant_range_km_median": float(item.get("slant_range_km", 0.0) or 0.0),
                "range_rate_km_s_median": float(item.get("range_rate_km_s", 0.0) or 0.0),
                "is_ascending": int(ascending),
                "pass_max_elevation_deg": float(contact.max_elevation_deg),
                "tle_age_hours": 0.0,
                "frequency_hz": satellite_frequency,
                "transmitter_type": "burst" if contact.satellite_norad == 25544 else ("continuous_digital" if contact.satellite_norad == 39634 else "continuous_analogue"),
                "bandwidth_hz": self.settings.bandwidth_hz,
                "precip_mm_h": float(snapshot.get("rain_rate_mmh", 0.0) or 0.0),
                "cloud_cover_pct": float(snapshot.get("cloud_cover", 12.0) or 0.0),
                "relative_humidity_pct": float(snapshot.get("humidity", 50.0) or 50.0),
                "temperature_c": float(snapshot.get("temperature", 25.0) or 25.0),
                "wind_speed_m_s": 0.0,
                "integrated_water_vapour": 0.0,
                "station_lat": float(station.get("lat", 0.0)),
                "station_lon": float(station.get("lon", 0.0)),
                "station_alt_m": float(station.get("alt", 0.0)),
                "station_baseline_offset_db": 0.0,
                "station_obs_count": station_count,
                "local_hour": int(timestamp.hour),
                "day_of_year": int(timestamp.timetuple().tm_yday),
                "elevation_bin": int(max(5, min(90, math.floor(max(0.0, float(item.get("elevation_deg", 0.0) or 0.0)) / 5.0) * 5))),
                "predicted_snr_db": float(item.get("snr_db", 0.0) or 0.0),
                "satellite_norad": contact.satellite_norad,
            })
        predictions = self.residual_model.predict_quantiles(pd.DataFrame(rows))
        base_snr = [float(item.get("snr_db", 0.0) or 0.0) for item in enriched]
        capacities: list[int] = []
        for quantile in ("p10_residual_db", "p50_residual_db", "p90_residual_db"):
            capacities.append(self._capacity_for_snr(enriched, [base + float(delta) for base, delta in zip(base_snr, predictions[quantile])]))
        p10, p50, p90 = sorted(capacities)
        drivers = [
            {"feature": "residual_p10_db", "contribution": round(float(predictions["p10_residual_db"].median()), 3), "unit": "dB", "fact_id": f"{contact.id}:residual-p10", "source": "d1_quantile_model"},
            {"feature": "residual_p50_db", "contribution": round(float(predictions["p50_residual_db"].median()), 3), "unit": "dB", "fact_id": f"{contact.id}:residual-p50", "source": "d1_quantile_model"},
            {"feature": "residual_p90_db", "contribution": round(float(predictions["p90_residual_db"].median()), 3), "unit": "dB", "fact_id": f"{contact.id}:residual-p90", "source": "d1_quantile_model"},
        ]
        return p10, p50, p90, drivers

    def _capacity_for_snr(self, profile: list[dict[str, Any]], snr_values: list[float]) -> int:
        total_bits = 0.0
        for index, (sample, snr) in enumerate(zip(profile, snr_values)):
            _, efficiency = select_modcod(float(snr))
            if efficiency <= 0:
                continue
            duration = float(self.settings.contact_sample_seconds)
            if index + 1 < len(profile):
                try:
                    duration = max(1.0, (parse_datetime(str(profile[index + 1]["timestamp"])) - parse_datetime(str(sample["timestamp"]))).total_seconds())
                except (KeyError, TypeError, ValueError):
                    pass
            total_bits += duration * self.settings.symbol_rate * efficiency
        usable = (1.0 - self.settings.protocol_overhead_frac) * (1.0 - self.settings.retransmission_allowance_frac)
        total_bits = max(0.0, total_bits - self.settings.acquisition_delay_s * self.settings.symbol_rate) * usable
        return max(0, int(total_bits / 8.0))

    def _measured_stats(self, contact: Contact) -> dict[str, float] | None:
        row = self.db.query_one(
            "SELECT AVG(snr_db) AS mean_snr, COUNT(*) AS count FROM snr_observations WHERE norad_id=? AND station_id=? AND LOWER(quality_flag)='good'",
            (contact.satellite_norad, contact.station_id),
        )
        if row is None or int(row["count"] or 0) == 0:
            return None
        values = [float(item["snr_db"]) for item in self.db.query_all(
            "SELECT snr_db FROM snr_observations WHERE norad_id=? AND station_id=? AND LOWER(quality_flag)='good' ORDER BY t DESC LIMIT 500",
            (contact.satellite_norad, contact.station_id),
        )]
        values.sort()
        return {"median_snr_db": values[len(values) // 2] if values else float(row["mean_snr"])}

    @staticmethod
    def _drivers(contact: Contact, station: dict[str, Any], rain_values: list[float], delta: float, source: str) -> list[dict[str, Any]]:
        mean_rain = sum(rain_values) / max(1, len(rain_values))
        return [
            {"feature": "elevation_profile", "contribution": round(contact.max_elevation_deg / 90.0 * 100.0, 2), "unit": "capacity-index", "fact_id": f"{contact.id}:elevation"},
            {"feature": "rain_rate_mm_h", "contribution": round(-mean_rain * 12.0, 2), "unit": "capacity-index", "fact_id": f"{contact.id}:rain"},
            {"feature": "station_reliability", "contribution": round((station["reliability_score"] - 0.75) * 100.0, 2), "unit": "capacity-index", "fact_id": f"{contact.id}:station"},
            {"feature": "snr_residual", "contribution": round(delta, 2), "unit": "bytes", "fact_id": f"{contact.id}:residual", "source": source},
        ]

    def _load(self, contact_id: str) -> CapacityForecast | None:
        row = self.db.query_one("SELECT * FROM capacity_forecasts WHERE contact_id=?", (contact_id,))
        if row is None:
            return None
        try:
            drivers = json.loads(row["drivers_json"] or "[]")
        except (TypeError, ValueError):
            drivers = []
        return CapacityForecast(
            contact_id=row["contact_id"],
            p10_bytes=int(row["p10"]),
            p50_bytes=int(row["p50"]),
            p90_bytes=int(row["p90"]),
            outage_probability=float(row["p_outage"]),
            model_version=row["model_version"],
            issued_at=parse_datetime(row["issued_at"]),
            snr_source=row["snr_source"],
            drivers=drivers,
        )

    def _persist(self, forecast: CapacityForecast) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO capacity_forecasts(contact_id,p10,p50,p90,p_outage,model_version,issued_at,snr_source,drivers_json) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                forecast.contact_id,
                forecast.p10_bytes,
                forecast.p50_bytes,
                forecast.p90_bytes,
                forecast.outage_probability,
                forecast.model_version,
                forecast.issued_at.isoformat(),
                forecast.snr_source,
                self.db.dumps(forecast.drivers),
            ),
        )

    def forecast_many(self, contacts: list[Contact], force_refresh: bool = False) -> dict[str, CapacityForecast]:
        return {contact.id: self.forecast(contact, force_refresh=force_refresh) for contact in contacts}
