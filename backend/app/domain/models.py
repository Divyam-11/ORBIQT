"""Small geometry value objects retained by the orbit API."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class GeometrySample:
    timestamp: datetime
    elevation_deg: float
    azimuth_deg: float
    slant_range_km: float
    range_rate_km_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp.isoformat(),
            "elevation_deg": self.elevation_deg,
            "azimuth_deg": self.azimuth_deg,
            "slant_range_km": self.slant_range_km,
            "range_rate_km_s": self.range_rate_km_s,
        }
