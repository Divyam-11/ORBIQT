"""Confidence evaluation and backup escalation around the deterministic plan."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..config import Settings
from ..domain.confidence import monte_carlo_delivery_confidence
from ..domain.models import CapacityForecast, Contact, Plan, Product
from .planner import Planner


class ReliabilityService:
    def __init__(self, planner: Planner, settings: Settings) -> None:
        self.planner = planner
        self.settings = settings

    def plan_with_confidence(
        self,
        products: list[Product],
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
        stations: list[dict[str, Any]],
        horizon_start: datetime,
        horizon_end: datetime,
        plan_id: str,
    ) -> tuple[Plan, dict[str, float], list[dict[str, Any]]]:
        plan = self.planner.solve(products, contacts, forecasts, stations, horizon_start, horizon_end, plan_id=plan_id)
        events: list[dict[str, Any]] = []
        confidence = monte_carlo_delivery_confidence(
            products,
            plan.allocations,
            forecasts,
            trials=self.settings.monte_carlo_trials,
            seed=self.settings.monte_carlo_seed,
        )
        by_product = {product.id: product for product in products}
        by_contact = {contact.id: contact for contact in contacts}
        used_contacts = {(allocation.product_id, allocation.contact_id) for allocation in plan.allocations}
        backup_map: dict[str, str] = {}
        for attempt in range(4):
            shortfall = [
                product
                for product in products
                if product.state not in {"delivered", "expired"}
                and confidence.get(product.id, 0.0) < product.required_confidence
            ]
            if not shortfall:
                break
            target = min(shortfall, key=lambda product: confidence.get(product.id, 0.0) - product.required_confidence)
            backup = self._best_backup(target, contacts, forecasts, plan, by_contact, used_contacts)
            if backup is None:
                events.append(
                    {
                        "type": "uncommittable",
                        "product_id": target.id,
                        "confidence": confidence.get(target.id, 0.0),
                        "required_confidence": target.required_confidence,
                    }
                )
                break
            before = confidence.get(target.id, 0.0)
            backup_map[target.id] = backup.id
            plan = self.planner.solve(
                products,
                contacts,
                forecasts,
                stations,
                horizon_start,
                horizon_end,
                plan_id=plan.id,
                forced_backups=backup_map,
            )
            # The planner re-solves the primary allocation each time; preserve
            # prior backups so successive escalation remains monotonic.
            for previous in [item for item in plan.allocations if item.role == "backup"]:
                used_contacts.add((previous.product_id, previous.contact_id))
            confidence = monte_carlo_delivery_confidence(
                products,
                plan.allocations,
                forecasts,
                trials=self.settings.monte_carlo_trials,
                seed=self.settings.monte_carlo_seed + attempt + 1,
            )
            after = confidence.get(target.id, 0.0)
            events.append(
                {
                    "type": "backup_reserved",
                    "product_id": target.id,
                    "contact_id": backup.id,
                    "confidence_before": before,
                    "confidence_after": after,
                }
            )
            used_contacts.add((target.id, backup.id))
        plan.confidence = confidence
        return plan, confidence, events

    @staticmethod
    def _best_backup(
        product: Product,
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
        plan: Plan,
        by_contact: dict[str, Contact],
        used_contacts: set[tuple[str, str]],
    ) -> Contact | None:
        primary_stations = {by_contact[item.contact_id].station_id for item in plan.allocations if item.product_id == product.id and item.role == "primary" and item.contact_id in by_contact}
        candidates = [
            contact
            for contact in contacts
            if contact.satellite_norad == product.satellite_norad
            and contact.los <= product.deadline
            and contact.id in forecasts
            and (product.id, contact.id) not in used_contacts
            and contact.station_id not in primary_stations
            and forecasts[contact.id].p10_bytes > 0
            and (not product.eligible_stations or contact.station_id in product.eligible_stations)
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda contact: (forecasts[contact.id].p10_bytes, -contact.los.timestamp()))
