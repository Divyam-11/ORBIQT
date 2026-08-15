from datetime import datetime, timedelta, timezone

from app.domain.capacity import interpolate_quantiles
from app.domain.confidence import monte_carlo_delivery_confidence
from app.domain.models import Allocation, CapacityForecast, Product
from app.domain.value import urgency


def test_urgency_increases_toward_deadline():
    now = datetime.now(timezone.utc)
    assert urgency(now + timedelta(hours=1), now) > urgency(now + timedelta(hours=24), now)


def test_quantiles_are_monotonic():
    forecast = CapacityForecast("C1", 10, 20, 40, 0.0, "test", datetime.now(timezone.utc))
    values = [interpolate_quantiles(forecast, q) for q in (0.1, 0.5, 0.9)]
    assert values == sorted(values)


def test_confidence_uses_backup_after_primary_outage():
    now = datetime.now(timezone.utc)
    product = Product("P1", "test", 1, 100, now, now + timedelta(hours=1), required_confidence=0.5)
    forecasts = {
        "primary": CapacityForecast("primary", 100, 100, 100, 1.0, "test", now),
        "backup": CapacityForecast("backup", 100, 100, 100, 0.0, "test", now),
    }
    allocations = [
        Allocation("plan", "P1", "primary", 100, 0, "primary"),
        Allocation("plan", "P1", "backup", 100, 0, "backup"),
    ]
    confidence = monte_carlo_delivery_confidence([product], allocations, forecasts, trials=100, seed=7)
    assert confidence["P1"] == 1.0

