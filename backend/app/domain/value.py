"""Product value curves used by the deterministic and CP-SAT planners."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from .models import Product


PRIORITY_WEIGHTS = {
    "critical": 16.0,
    "high": 8.0,
    "routine": 3.0,
    "bulk": 1.0,
}


def urgency(deadline: datetime, now: datetime, horizon_seconds: float | None = None) -> float:
    """Return a smooth, bounded urgency multiplier.

    The exponential grows rapidly near a deadline but remains finite after a
    deadline so an expired product can be reported instead of crashing a solve.
    """

    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    remaining = (deadline - now).total_seconds()
    if remaining <= 0:
        return 64.0
    scale = horizon_seconds or 24 * 3600
    ratio = min(1.0, max(0.0, remaining / scale))
    return 1.0 + 5.0 * math.exp(-4.0 * ratio)


def priority_weight(priority: str) -> float:
    return PRIORITY_WEIGHTS.get(priority, PRIORITY_WEIGHTS["routine"])


def product_value(product: Product, now: datetime) -> float:
    return priority_weight(product.priority) * urgency(product.deadline, now) * max(0.0, 1.0 - product.delivered_bytes / product.size_bytes)


def value_density(product: Product, now: datetime) -> float:
    return product_value(product, now) / max(1, product.remaining_bytes)

