"""Constrained contact allocation with an optional CP-SAT engine.

The deterministic fallback follows the same committed/flex semantics and is
kept intentionally small so the service remains runnable before OR-Tools is
installed.  Production installs use CP-SAT automatically.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime
from typing import Any, Iterable

from ..config import Settings
from ..domain.models import Allocation, CapacityForecast, Contact, Plan, Product
from ..domain.value import value_density
from ..utils import stable_id, utc_now

try:  # Optional dependency: the fallback is still fully deterministic.
    from ortools.sat.python import cp_model
except ImportError:  # pragma: no cover - exercised only when dependency absent
    cp_model = None


class Planner:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def solve(
        self,
        products: list[Product],
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
        stations: list[dict[str, Any]],
        horizon_start: datetime,
        horizon_end: datetime,
        plan_id: str | None = None,
        force_include: str | None = None,
        mode: str = "p10",
        forced_backups: dict[str, str] | None = None,
    ) -> Plan:
        plan_id = plan_id or stable_id("PLN", horizon_start.isoformat(), horizon_end.isoformat(), utc_now().isoformat(), length=16)
        if cp_model is not None:
            try:
                plan = self._solve_cpsat(
                    products, contacts, forecasts, stations, horizon_start, horizon_end, plan_id, force_include, mode
                )
                if forced_backups:
                    self._add_backups(plan, products, contacts, forecasts, stations, forced_backups)
                return plan
            except Exception:
                # A bad optional solver install must not take down the API; the
                # exact same request is solved by the auditable fallback.
                pass
        plan = self._solve_greedy(
            products, contacts, forecasts, stations, horizon_start, horizon_end, plan_id, force_include, mode
        )
        if forced_backups:
            self._add_backups(plan, products, contacts, forecasts, stations, forced_backups)
        return plan

    def _eligible(self, product: Product, contact: Contact) -> bool:
        if contact.satellite_norad != product.satellite_norad:
            return False
        if contact.los > product.deadline:
            return False
        if product.eligible_stations and contact.station_id not in product.eligible_stations:
            return False
        return True

    def _solve_greedy(
        self,
        products: list[Product],
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
        stations: list[dict[str, Any]],
        horizon_start: datetime,
        horizon_end: datetime,
        plan_id: str,
        force_include: str | None,
        mode: str,
    ) -> Plan:
        now = horizon_start
        ordered_products = sorted(
            [product for product in products if product.state not in {"delivered", "expired"}],
            key=lambda product: (0 if product.id == force_include else 1, -value_density(product, now), product.deadline, product.created_at),
        )
        contacts = sorted(contacts, key=lambda contact: (contact.los, -contact.max_elevation_deg, contact.id))
        station_map = {station["id"]: station for station in stations}
        committed_left = {
            contact.id: max(0, forecasts[contact.id].p50_bytes if mode == "p50" else forecasts[contact.id].p10_bytes)
            for contact in contacts
            if contact.id in forecasts
        }
        total_left = {contact.id: forecasts[contact.id].p90_bytes for contact in contacts if contact.id in forecasts}
        active: list[Contact] = []
        allocations: list[Allocation] = []
        product_committed: dict[str, int] = defaultdict(int)
        product_flex: dict[str, int] = defaultdict(int)

        def can_activate(contact: Contact) -> bool:
            if contact in active:
                return True
            station = station_map.get(contact.station_id, {"antennas": 1, "setup_s": 0, "teardown_s": 0})
            setup_start = contact.aos.timestamp() - station["setup_s"]
            teardown_end = contact.los.timestamp() + station["teardown_s"]
            overlaps = 0
            for other in active:
                if other.station_id != contact.station_id:
                    continue
                other_start = other.aos.timestamp() - station_map.get(other.station_id, station)["setup_s"]
                other_end = other.los.timestamp() + station_map.get(other.station_id, station)["teardown_s"]
                if setup_start < other_end and other_start < teardown_end:
                    overlaps += 1
            return overlaps < int(station.get("antennas", 1))

        def add_allocation(product: Product, contact: Contact, committed: int, flex: int) -> None:
            if committed <= 0 and flex <= 0:
                return
            if contact not in active:
                active.append(contact)
            allocations.append(
                Allocation(
                    plan_id=plan_id,
                    product_id=product.id,
                    contact_id=contact.id,
                    committed_bytes=int(committed),
                    flex_bytes=int(flex),
                    role="primary",
                    order_index=sum(1 for item in allocations if item.contact_id == contact.id),
                )
            )
            committed_left[contact.id] = max(0, committed_left.get(contact.id, 0) - committed)
            total_left[contact.id] = max(0, total_left.get(contact.id, 0) - committed - flex)
            product_committed[product.id] += committed
            product_flex[product.id] += flex

        for product in ordered_products:
            remaining = product.remaining_bytes
            candidates = [contact for contact in contacts if contact.id in forecasts and self._eligible(product, contact) and can_activate(contact)]
            if not candidates:
                continue
            # Atomic products must fit on one contact.  Progressive products can
            # be spread over the earliest useful contacts.
            if not product.splittable:
                candidates = [contact for contact in candidates if total_left.get(contact.id, 0) >= remaining]
                if not candidates:
                    continue
                contact = max(candidates, key=lambda item: (committed_left.get(item.id, 0), -item.los.timestamp()))
                committed = min(remaining, committed_left.get(contact.id, 0))
                flex = remaining - committed
                add_allocation(product, contact, committed, flex)
                continue
            for contact in candidates:
                if remaining <= 0:
                    break
                conservative = min(remaining, committed_left.get(contact.id, 0))
                committed = conservative
                remaining -= committed
                optimistic = min(remaining, max(0, total_left.get(contact.id, 0)))
                flex = optimistic
                remaining -= flex
                add_allocation(product, contact, committed, flex)

        objective = 0.0
        for allocation in allocations:
            product = next((item for item in products if item.id == allocation.product_id), None)
            if product:
                density = value_density(product, now)
                objective += density * (self.settings.commit_weight * allocation.committed_bytes + self.settings.flex_weight * allocation.flex_bytes)
        status = "GREEDY_FEASIBLE" if allocations or not products else "GREEDY_EMPTY"
        return Plan(
            id=plan_id,
            created_at=utc_now(),
            horizon_start=horizon_start,
            horizon_end=horizon_end,
            objective_value=round(objective, 4),
            solver_status=status,
            allocations=allocations,
        )

    def _solve_cpsat(
        self,
        products: list[Product],
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
        stations: list[dict[str, Any]],
        horizon_start: datetime,
        horizon_end: datetime,
        plan_id: str,
        force_include: str | None,
        mode: str,
    ) -> Plan:
        assert cp_model is not None
        model = cp_model.CpModel()
        scale = 1000
        committed_vars: dict[tuple[str, str], Any] = {}
        flex_vars: dict[tuple[str, str], Any] = {}
        used_vars: dict[tuple[str, str], Any] = {}
        active_vars: dict[str, Any] = {}
        products_by_id = {product.id: product for product in products}

        for contact in contacts:
            if contact.id not in forecasts:
                continue
            active_vars[contact.id] = model.NewBoolVar(f"active_{contact.id}")
            for product in products:
                if not self._eligible(product, contact):
                    continue
                key = (product.id, contact.id)
                committed_vars[key] = model.NewIntVar(0, product.remaining_bytes, f"committed_{product.id}_{contact.id}")
                flex_vars[key] = model.NewIntVar(0, product.remaining_bytes, f"flex_{product.id}_{contact.id}")
                used_vars[key] = model.NewBoolVar(f"used_{product.id}_{contact.id}")
                model.Add(committed_vars[key] + flex_vars[key] <= product.remaining_bytes * used_vars[key])
                model.Add(active_vars[contact.id] >= used_vars[key])

        for contact in contacts:
            relevant = [key for key in committed_vars if key[1] == contact.id]
            if not relevant:
                continue
            conservative = forecasts[contact.id].p50_bytes if mode == "p50" else forecasts[contact.id].p10_bytes
            model.Add(sum(committed_vars[key] for key in relevant) <= conservative)
            model.Add(sum(committed_vars[key] + flex_vars[key] for key in relevant) <= forecasts[contact.id].p90_bytes)

        for product in products:
            relevant = [key for key in used_vars if key[0] == product.id]
            if not product.splittable and relevant:
                model.Add(sum(used_vars[key] for key in relevant) <= 1)
            if product.id == force_include and relevant:
                model.Add(sum(used_vars[key] for key in relevant) >= 1)

        for station in stations:
            intervals = []
            demands = []
            for contact in contacts:
                if contact.station_id != station["id"] or contact.id not in active_vars:
                    continue
                start = int((contact.aos - horizon_start).total_seconds()) - int(station.get("setup_s", 0))
                duration = max(1, int((contact.los - contact.aos).total_seconds()) + int(station.get("setup_s", 0)) + int(station.get("teardown_s", 0)))
                interval = model.NewOptionalIntervalVar(start, duration, start + duration, active_vars[contact.id], f"interval_{contact.id}")
                intervals.append(interval)
                demands.append(1)
            if intervals:
                model.AddCumulative(intervals, demands, int(station.get("antennas", 1)))

        for product in products:
            relevant = [key for key in committed_vars if key[0] == product.id]
            if relevant:
                model.Add(sum(committed_vars[key] + flex_vars[key] for key in relevant) <= product.remaining_bytes)

        objective_terms = []
        for key, variable in committed_vars.items():
            density = value_density(products_by_id[key[0]], horizon_start)
            objective_terms.append(int(round(density * self.settings.commit_weight * scale)) * variable)
            objective_terms.append(int(round(density * self.settings.flex_weight * scale)) * flex_vars[key])
        model.Maximize(sum(objective_terms) if objective_terms else 0)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.settings.solver_time_limit_s
        solver.parameters.random_seed = self.settings.solver_seed
        solver.parameters.num_search_workers = 1
        status = solver.Solve(model)
        if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
            raise RuntimeError("CP-SAT returned no feasible solution")
        allocations: list[Allocation] = []
        for key, variable in committed_vars.items():
            committed = int(solver.Value(variable))
            flex = int(solver.Value(flex_vars[key]))
            if committed or flex:
                contact_id = key[1]
                allocations.append(
                    Allocation(
                        plan_id=plan_id,
                        product_id=key[0],
                        contact_id=contact_id,
                        committed_bytes=committed,
                        flex_bytes=flex,
                        role="primary",
                        order_index=sum(1 for item in allocations if item.contact_id == contact_id),
                    )
                )
        status_name = "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE"
        return Plan(
            id=plan_id,
            created_at=utc_now(),
            horizon_start=horizon_start,
            horizon_end=horizon_end,
            objective_value=round(solver.ObjectiveValue() / scale, 4),
            solver_status=status_name,
            allocations=allocations,
        )

    def _add_backups(
        self,
        plan: Plan,
        products: list[Product],
        contacts: list[Contact],
        forecasts: dict[str, CapacityForecast],
        stations: list[dict[str, Any]],
        forced_backups: dict[str, str],
    ) -> None:
        by_product = {product.id: product for product in products}
        by_contact = {contact.id: contact for contact in contacts}
        station_map = {station["id"]: station for station in stations}
        next_order: dict[str, int] = defaultdict(int)
        active_contact_ids = {item.contact_id for item in plan.allocations}
        for allocation in plan.allocations:
            next_order[allocation.contact_id] = max(next_order[allocation.contact_id], allocation.order_index + 1)
        for product_id, contact_id in forced_backups.items():
            product = by_product.get(product_id)
            contact = by_contact.get(contact_id)
            forecast = forecasts.get(contact_id)
            if not product or not contact or not forecast or not self._eligible(product, contact):
                continue
            if contact_id not in active_contact_ids:
                station = station_map.get(contact.station_id, {"antennas": 1, "setup_s": 0, "teardown_s": 0})
                start = contact.aos.timestamp() - station.get("setup_s", 0)
                end = contact.los.timestamp() + station.get("teardown_s", 0)
                overlaps = 0
                for active_id in active_contact_ids:
                    other = by_contact.get(active_id)
                    if other is None or other.station_id != contact.station_id:
                        continue
                    other_station = station_map.get(other.station_id, station)
                    other_start = other.aos.timestamp() - other_station.get("setup_s", 0)
                    other_end = other.los.timestamp() + other_station.get("teardown_s", 0)
                    if start < other_end and other_start < end:
                        overlaps += 1
                if overlaps >= int(station.get("antennas", 1)):
                    continue
            # A backup is insurance, not a second portion of the product.  It
            # intentionally duplicates the primary reservation so a failed
            # primary contact can carry the same useful bytes.
            current_committed = sum(item.committed_bytes for item in plan.allocations if item.contact_id == contact_id)
            current_total = sum(item.total_bytes for item in plan.allocations if item.contact_id == contact_id)
            reserve = max(
                0,
                min(
                    product.useful_bytes,
                    max(0, forecast.p10_bytes - current_committed),
                    max(0, forecast.p90_bytes - current_total),
                ),
            )
            if reserve <= 0:
                continue
            plan.allocations.append(
                Allocation(
                    plan_id=plan.id,
                    product_id=product_id,
                    contact_id=contact_id,
                    committed_bytes=reserve,
                    flex_bytes=0,
                    role="backup",
                    order_index=next_order[contact_id],
                )
            )
            next_order[contact_id] += 1
            active_contact_ids.add(contact_id)


def cpsat_solve(
    products: list[Product],
    contacts: list[Contact],
    forecasts: dict[str, CapacityForecast],
    stations: list[dict[str, Any]],
    horizon_start: datetime,
    horizon_end: datetime,
    settings: Settings | None = None,
    **kwargs: Any,
) -> Plan:
    """Plan-named functional entrypoint for notebooks and small tests."""

    return Planner(settings or Settings()).solve(
        products,
        contacts,
        forecasts,
        stations,
        horizon_start,
        horizon_end,
        **kwargs,
    )
