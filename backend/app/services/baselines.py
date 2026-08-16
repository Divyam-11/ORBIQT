"""Small reference schedulers used for evaluation comparisons."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.models import Allocation, CapacityForecast, Contact, Product
from ..domain.value import priority_weight, value_density


def _run(order: list[Product], contacts: list[Contact], forecasts: dict[str, CapacityForecast], mode: str) -> list[Allocation]:
    allocations: list[Allocation] = []
    remaining = {contact.id: (forecasts[contact.id].p50_bytes if mode == "p50" else forecasts[contact.id].p90_bytes) for contact in contacts if contact.id in forecasts}
    for product in order:
        need = product.remaining_bytes
        for contact in sorted(contacts, key=lambda item: item.aos):
            if need <= 0 or contact.id not in remaining or contact.satellite_norad != product.satellite_norad or contact.los > product.deadline:
                continue
            amount = min(need, remaining[contact.id])
            if amount <= 0:
                continue
            allocations.append(Allocation("baseline", product.id, contact.id, amount if mode != "flex" else 0, amount if mode == "flex" else 0, "primary", len([a for a in allocations if a.contact_id == contact.id])))
            remaining[contact.id] -= amount
            need -= amount
            if not product.splittable:
                break
    return allocations


def fifo(products: list[Product], contacts: list[Contact], forecasts: dict[str, CapacityForecast]) -> list[Allocation]:
    return _run(sorted(products, key=lambda product: (product.created_at, product.deadline)), contacts, forecasts, "p50")


def priority_greedy(products: list[Product], contacts: list[Contact], forecasts: dict[str, CapacityForecast], now: datetime) -> list[Allocation]:
    return _run(sorted(products, key=lambda product: (-priority_weight(product.priority), -value_density(product, now))), contacts, forecasts, "p50")


def deterministic_p50(products: list[Product], contacts: list[Contact], forecasts: dict[str, CapacityForecast], now: datetime) -> list[Allocation]:
    return _run(sorted(products, key=lambda product: (-value_density(product, now), product.deadline)), contacts, forecasts, "p50")

