"""Quantile distributions and deterministic sampling primitives."""

from __future__ import annotations

import random

from .models import CapacityForecast


def interpolate_quantiles(forecast: CapacityForecast, quantile: float) -> float:
    """Piecewise-linear inverse CDF through p10/p50/p90."""

    q = min(1.0, max(0.0, float(quantile)))
    if q <= 0.1:
        # Outage probability is modelled separately.  A non-outage draw below
        # the p10 line should not silently violate the very guarantee p10 is
        # meant to represent.
        return float(forecast.p10_bytes)
    if q <= 0.5:
        fraction = (q - 0.1) / 0.4
        return forecast.p10_bytes + fraction * (forecast.p50_bytes - forecast.p10_bytes)
    if q <= 0.9:
        fraction = (q - 0.5) / 0.4
        return forecast.p50_bytes + fraction * (forecast.p90_bytes - forecast.p50_bytes)
    tail = (q - 0.9) / 0.1
    return forecast.p90_bytes + tail * max(0, forecast.p90_bytes - forecast.p50_bytes) * 0.25


def sample_capacity(forecast: CapacityForecast, rng: random.Random, regional_factor: float = 0.0) -> int:
    if rng.random() < forecast.outage_probability:
        return 0
    # A shared weather factor shifts nearby contacts together.  Positive values
    # are clear conditions; negative values represent a rain cell.
    q = min(0.999, max(0.001, rng.random() + regional_factor * 0.08))
    value = interpolate_quantiles(forecast, q)
    return max(0, int(round(value)))


def sample_from_quantiles(forecast: CapacityForecast, rng: random.Random, weather_factor: float = 0.0) -> int:
    """Plan-named alias used by evaluation code and notebooks."""

    return sample_capacity(forecast, rng, weather_factor)
