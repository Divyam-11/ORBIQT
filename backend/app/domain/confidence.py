"""Monte-Carlo delivery confidence, independent of persistence and HTTP."""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Iterable

from .capacity import sample_capacity
from .models import Allocation, CapacityForecast, Product


def monte_carlo_delivery_confidence(
    products: Iterable[Product],
    allocations: Iterable[Allocation],
    forecasts: dict[str, CapacityForecast],
    trials: int = 1000,
    seed: int = 1337,
) -> dict[str, float]:
    """Estimate probability each product reaches its useful fraction.

    Backup allocations are used only after primary allocations have been
    exhausted.  A regional factor is shared by all contacts in one trial so
    nearby stations are not incorrectly treated as independent backups.
    """

    products_by_id = {product.id: product for product in products}
    grouped: dict[str, list[Allocation]] = defaultdict(list)
    for allocation in allocations:
        if allocation.product_id in products_by_id and allocation.contact_id in forecasts:
            grouped[allocation.product_id].append(allocation)

    hits = {product_id: 0 for product_id in products_by_id}
    rng = random.Random(seed)
    trials = max(1, int(trials))
    for _ in range(trials):
        regional_factor = rng.uniform(-1.0, 1.0)
        realised = {
            contact_id: sample_capacity(forecast, rng, regional_factor)
            for contact_id, forecast in forecasts.items()
        }
        for product_id, product in products_by_id.items():
            primary = sorted((a for a in grouped[product_id] if a.role == "primary"), key=lambda a: a.order_index)
            backup = sorted((a for a in grouped[product_id] if a.role == "backup"), key=lambda a: a.order_index)
            delivered = 0
            remaining_capacity = dict(realised)
            for allocation in primary:
                usable = min(remaining_capacity.get(allocation.contact_id, 0), allocation.total_bytes)
                delivered += usable
                remaining_capacity[allocation.contact_id] = max(0, remaining_capacity.get(allocation.contact_id, 0) - usable)
            if delivered < product.useful_bytes:
                for allocation in backup:
                    usable = min(remaining_capacity.get(allocation.contact_id, 0), allocation.total_bytes)
                    delivered += usable
                    remaining_capacity[allocation.contact_id] = max(0, remaining_capacity.get(allocation.contact_id, 0) - usable)
                    if delivered >= product.useful_bytes:
                        break
            if delivered >= product.useful_bytes:
                hits[product_id] += 1
    return {product_id: round(count / trials, 6) for product_id, count in hits.items()}


def monte_carlo_confidence(
    products: Iterable[Product],
    allocations: Iterable[Allocation],
    forecasts: dict[str, CapacityForecast],
    n: int = 1000,
    seed: int = 1337,
) -> dict[str, float]:
    """Compatibility alias matching the rebuild plan's pseudocode."""

    return monte_carlo_delivery_confidence(products, allocations, forecasts, trials=n, seed=seed)
