"""Pass replay and reconciliation for the evaluation/demo loop."""

from __future__ import annotations

import random
from datetime import datetime
from typing import Any

from ..domain.capacity import sample_capacity
from ..domain.models import CapacityForecast
from ..utils import utc_now
from .commitments import CommitmentService
from .contacts import ContactService
from .forecaster import CapacityForecaster
from .repositories import PlanRepository, ProductRepository


class ReplayService:
    def __init__(
        self,
        db: Any,
        contacts: ContactService,
        forecaster: CapacityForecaster,
        products: ProductRepository,
        plans: PlanRepository,
        commitments: CommitmentService,
    ) -> None:
        self.db = db
        self.contacts = contacts
        self.forecaster = forecaster
        self.products = products
        self.plans = plans
        self.commitments = commitments

    def replay_pass(
        self,
        contact_id: str,
        plan_id: str | None = None,
        factor: float | None = None,
        outage: bool = False,
        scripted_capacity: int | None = None,
        seed: int = 1337,
        source: str = "simulated",
    ) -> dict[str, Any]:
        contact = self.contacts.get(contact_id)
        if contact is None:
            raise KeyError(f"Unknown contact '{contact_id}'.")
        plan = self.plans.get(plan_id) if plan_id else self.plans.current()
        if plan is None:
            raise KeyError("No plan is available for replay.")
        forecast = self.forecaster.forecast(contact)
        rng = random.Random(seed)
        if scripted_capacity is not None:
            actual_capacity = max(0, int(scripted_capacity))
        elif outage:
            actual_capacity = 0
        else:
            actual_capacity = sample_capacity(forecast, rng) if factor is None else max(0, int(round(forecast.p50_bytes * float(factor))))
        remaining = actual_capacity
        delivered_by_product: dict[str, int] = {}
        allocations = sorted(
            [item for item in plan.allocations if item.contact_id == contact_id],
            key=lambda item: item.order_index,
        )
        for allocation in allocations:
            if remaining <= 0:
                break
            amount = min(remaining, allocation.total_bytes)
            delivered_by_product[allocation.product_id] = delivered_by_product.get(allocation.product_id, 0) + amount
            remaining -= amount
        updated_products = []
        for product_id, delivered in delivered_by_product.items():
            product = self.products.get(product_id)
            if product is None:
                continue
            new_total = min(product.size_bytes, product.delivered_bytes + delivered)
            if new_total >= product.size_bytes:
                state = "delivered"
            elif new_total > 0:
                state = "partial"
            else:
                state = product.state
            updated = self.products.update_delivery(product_id, new_total, state)
            if updated:
                updated_products.append(updated.to_dict())
        predicted = forecast.p50_bytes
        self.db.execute(
            "INSERT OR REPLACE INTO pass_results(contact_id,actual_bytes,actual_snr_series,predicted_p50,residual,source,created_at) VALUES(?,?,?,?,?,?,?)",
            (
                contact_id,
                actual_capacity,
                self.db.dumps([]),
                predicted,
                actual_capacity - predicted,
                source,
                utc_now().isoformat(),
            ),
        )
        event = {
            "contact_id": contact_id,
            "plan_id": plan.id,
            "actual_bytes": actual_capacity,
            "predicted_p50": predicted,
            "remaining_capacity": remaining,
            "delivered_by_product": delivered_by_product,
            "source": source,
        }
        self.db.execute("INSERT INTO domain_events(at,type,payload_json) VALUES(?,?,?)", (utc_now().isoformat(), "pass.replayed", self.db.dumps(event)))
        health_confidence = dict(plan.confidence)
        for commitment in self.commitments.list(status="open"):
            if commitment.plan_id != plan.id or not any(item.get("contact_id") == contact_id for item in commitment.contact_chain):
                continue
            promised_on_contact = sum(
                item.committed_bytes
                for item in allocations
                if item.product_id == commitment.product_id and item.role == "primary"
            )
            if actual_capacity < promised_on_contact:
                # A failed primary invalidates the current promise until the
                # backup/replan path restores it.
                health_confidence[commitment.product_id] = min(
                    health_confidence.get(commitment.product_id, 0.0),
                    actual_capacity / max(1, promised_on_contact),
                )
        health = self.commitments.health_check(health_confidence)
        for commitment in self.commitments.list(status="open"):
            if commitment.plan_id != plan.id:
                continue
            product = self.products.get(commitment.product_id)
            if product is not None and product.delivered_bytes >= product.useful_bytes:
                self.commitments.mark_result(
                    commitment.id,
                    met=True,
                    payload={"contact_id": contact_id, "actual_bytes": actual_capacity},
                )
        replan_requested = bool(health)
        if replan_requested:
            self.db.execute(
                "INSERT INTO domain_events(at,type,payload_json) VALUES(?,?,?)",
                (utc_now().isoformat(), "plan.replan_requested", self.db.dumps({"plan_id": plan.id, "reason": "commitment_at_risk", "contact_id": contact_id})),
            )
        return {**event, "updated_products": updated_products, "commitment_events": health, "replan_requested": replan_requested}

    def scenario(self, name: str, contact_id: str | None = None, plan_id: str | None = None) -> dict[str, Any]:
        plan = self.plans.get(plan_id) if plan_id else self.plans.current()
        if plan is None:
            raise KeyError("No plan is available for replay.")
        if not contact_id:
            contact_id = plan.allocations[0].contact_id if plan.allocations else None
        if not contact_id:
            raise KeyError("No allocated contact is available for replay.")
        scenarios = {
            "total_outage": {"outage": True},
            "degraded": {"factor": 0.7},
            "70% of p50": {"factor": 0.7},
            "good_pass": {"factor": 1.15},
        }
        if name not in scenarios:
            raise ValueError(f"Unknown replay scenario '{name}'.")
        return self.replay_pass(contact_id, plan.id, **scenarios[name])
