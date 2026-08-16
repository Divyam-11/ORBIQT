"""Fact-first explanations derived from solver and forecast artifacts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.models import CapacityForecast, Contact, Plan, Product
from ..domain.value import value_density


class ExplanationService:
    def build_facts(
        self,
        plan: Plan,
        products: list[Product],
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
    ) -> list[dict[str, Any]]:
        products_by_id = {product.id: product for product in products}
        contacts_by_id = {contact.id: contact for contact in contacts}
        facts: list[dict[str, Any]] = []
        for contact in contacts:
            forecast = forecasts.get(contact.id)
            if not forecast:
                continue
            allocated = sum(item.total_bytes for item in plan.allocations if item.contact_id == contact.id and item.role == "primary")
            slack = max(0, forecast.p10_bytes - sum(item.committed_bytes for item in plan.allocations if item.contact_id == contact.id))
            if allocated and slack == 0:
                facts.append(
                    {
                        "fact_id": f"{contact.id}:capacity",
                        "type": "BindingCapacity",
                        "contact_id": contact.id,
                        "text": f"Contact {contact.id} is at conservative capacity with 0 bytes free.",
                        "values": {"p10_bytes": forecast.p10_bytes, "slack_bytes": slack},
                    }
                )
        for product in products:
            product_allocations = [item for item in plan.allocations if item.product_id == product.id]
            eligible = [contact for contact in contacts if contact.satellite_norad == product.satellite_norad and contact.los <= product.deadline]
            if not eligible:
                facts.append(
                    {
                        "fact_id": f"{product.id}:deadline",
                        "type": "DeadlineInfeasible",
                        "product_id": product.id,
                        "text": f"No eligible contact for {product.name} ends before its deadline.",
                    }
                )
            if len({item.contact_id for item in product_allocations}) > 1:
                facts.append(
                    {
                        "fact_id": f"{product.id}:split",
                        "type": "SplitRequired",
                        "product_id": product.id,
                        "text": f"{product.name} spans {len({item.contact_id for item in product_allocations})} contacts.",
                    }
                )
            if any(item.role == "backup" for item in product_allocations):
                confidence = plan.confidence.get(product.id, 0.0)
                facts.append(
                    {
                        "fact_id": f"{product.id}:backup",
                        "type": "BackupReserved",
                        "product_id": product.id,
                        "text": f"A backup contact was reserved for {product.name} after confidence evaluation.",
                        "values": {"confidence": confidence},
                    }
                )
        for contact_id, forecast in forecasts.items():
            for driver in forecast.drivers[:3]:
                facts.append(
                    {
                        "fact_id": driver.get("fact_id", f"{contact_id}:driver:{driver.get('feature')}"),
                        "type": "ForecastDriver",
                        "contact_id": contact_id,
                        "feature": driver.get("feature"),
                        "contribution": driver.get("contribution"),
                        "text": f"{driver.get('feature')} contributes {driver.get('contribution')} {driver.get('unit', '')} to the forecast.",
                    }
                )
        plan.explanations = facts
        return facts

    @staticmethod
    def render(facts: list[dict[str, Any]]) -> str:
        if not facts:
            return "The solver found no binding constraint; no additional explanation facts were recorded."
        binding = [fact["text"] for fact in facts if fact.get("type") in {"BindingCapacity", "DeadlineInfeasible", "SplitRequired", "BackupReserved"}]
        drivers = [fact["text"] for fact in facts if fact.get("type") == "ForecastDriver"]
        sentences = binding[:2] + drivers[:1]
        return " ".join(sentences)

    def why_not(
        self,
        product: Product,
        plan: Plan,
        products: list[Product],
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
    ) -> dict[str, Any]:
        allocated = [item for item in plan.allocations if item.product_id == product.id]
        if allocated:
            return {
                "product_id": product.id,
                "included": True,
                "counterfactuals": [{"type": "already_included", "text": f"{product.name} is included in the current plan."}],
            }
        eligible = [contact for contact in contacts if contact.satellite_norad == product.satellite_norad and contact.los <= product.deadline and contact.id in forecasts]
        if not eligible:
            return {
                "product_id": product.id,
                "included": False,
                "facts": [{"type": "DeadlineInfeasible", "text": "No eligible contact reaches the product before its deadline."}],
                "counterfactuals": [{"type": "deadline", "suggestion": "Relax the deadline or add an eligible station."}],
            }
        largest = max(forecasts[contact.id].p10_bytes for contact in eligible)
        return {
            "product_id": product.id,
            "included": False,
            "facts": [
                {
                    "type": "Displaced",
                    "text": f"The product needs {product.size_bytes} bytes but the largest eligible conservative contact has {largest} bytes.",
                    "values": {"required_bytes": product.size_bytes, "largest_p10_bytes": largest},
                }
            ],
            "counterfactuals": [
                {"type": "confidence", "value": 0.9, "suggestion": "Lower the required confidence to make more capacity usable."},
                {"type": "priority", "value": "critical", "suggestion": "Raise priority so the product displaces lower-value traffic."},
                {"type": "split", "value": True, "suggestion": "Allow the product to straddle multiple contacts."},
            ],
        }

