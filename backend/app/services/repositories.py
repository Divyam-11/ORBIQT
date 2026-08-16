"""Persistence mappers for core domain objects."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ..db import Database
from ..domain.models import Allocation, Commitment, Plan, Product
from ..utils import parse_datetime


class ProductRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, product: Product) -> Product:
        self.db.execute(
            "INSERT OR REPLACE INTO products(id,name,satellite_norad,size_bytes,created_at,deadline,priority,required_confidence,splittable,progressive,min_useful_fraction,eligible_stations_json,state,delivered_bytes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                product.id,
                product.name,
                product.satellite_norad,
                product.size_bytes,
                product.created_at.isoformat(),
                product.deadline.isoformat(),
                product.priority,
                product.required_confidence,
                int(product.splittable),
                int(product.progressive),
                product.min_useful_fraction,
                self.db.dumps(product.eligible_stations) if product.eligible_stations is not None else None,
                product.state,
                product.delivered_bytes,
            ),
        )
        return product

    def get(self, product_id: str) -> Product | None:
        row = self.db.query_one("SELECT * FROM products WHERE id=?", (product_id,))
        return self._from_row(row) if row else None

    def list(self, state: str | None = None) -> list[Product]:
        if state:
            rows = self.db.query_all("SELECT * FROM products WHERE state=? ORDER BY deadline,created_at", (state,))
        else:
            rows = self.db.query_all("SELECT * FROM products ORDER BY deadline,created_at")
        return [self._from_row(row) for row in rows]

    def delete(self, product_id: str) -> bool:
        row = self.db.query_one("SELECT id FROM products WHERE id=?", (product_id,))
        if row is None:
            return False
        self.db.execute("DELETE FROM products WHERE id=?", (product_id,))
        return True

    def update_delivery(self, product_id: str, delivered_bytes: int, state: str) -> Product | None:
        self.db.execute("UPDATE products SET delivered_bytes=?,state=? WHERE id=?", (delivered_bytes, state, product_id))
        return self.get(product_id)

    @staticmethod
    def _from_row(row: Any) -> Product:
        eligible = None
        if row["eligible_stations_json"]:
            try:
                eligible = json.loads(row["eligible_stations_json"])
            except (TypeError, ValueError):
                eligible = None
        return Product(
            id=row["id"],
            name=row["name"],
            satellite_norad=int(row["satellite_norad"]),
            size_bytes=int(row["size_bytes"]),
            created_at=parse_datetime(row["created_at"]),
            deadline=parse_datetime(row["deadline"]),
            priority=row["priority"],
            required_confidence=float(row["required_confidence"]),
            splittable=bool(row["splittable"]),
            progressive=bool(row["progressive"]),
            min_useful_fraction=float(row["min_useful_fraction"]),
            eligible_stations=eligible,
            state=row["state"],
            delivered_bytes=int(row["delivered_bytes"]),
        )


class PlanRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, plan: Plan) -> Plan:
        self.db.execute(
            "INSERT OR REPLACE INTO plans(id,created_at,horizon_start,horizon_end,objective_value,solver_status,certificate_json,confidence_json,explanation_json) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                plan.id,
                plan.created_at.isoformat(),
                plan.horizon_start.isoformat(),
                plan.horizon_end.isoformat(),
                plan.objective_value,
                plan.solver_status,
                self.db.dumps(plan.certificate),
                self.db.dumps(plan.confidence),
                self.db.dumps(plan.explanations),
            ),
        )
        self.db.execute("DELETE FROM allocations WHERE plan_id=?", (plan.id,))
        self.db.executemany(
            "INSERT INTO allocations(plan_id,product_id,contact_id,committed,flex,role,order_index) VALUES(?,?,?,?,?,?,?)",
            [
                (
                    allocation.plan_id,
                    allocation.product_id,
                    allocation.contact_id,
                    allocation.committed_bytes,
                    allocation.flex_bytes,
                    allocation.role,
                    allocation.order_index,
                )
                for allocation in plan.allocations
            ],
        )
        return plan

    def get(self, plan_id: str) -> Plan | None:
        row = self.db.query_one("SELECT * FROM plans WHERE id=?", (plan_id,))
        if row is None:
            return None
        allocations = [
            Allocation(
                plan_id=item["plan_id"],
                product_id=item["product_id"],
                contact_id=item["contact_id"],
                committed_bytes=int(item["committed"]),
                flex_bytes=int(item["flex"]),
                role=item["role"],
                order_index=int(item["order_index"]),
            )
            for item in self.db.query_all("SELECT * FROM allocations WHERE plan_id=? ORDER BY contact_id,order_index,id", (plan_id,))
        ]
        try:
            certificate = json.loads(row["certificate_json"] or "{}")
            confidence = json.loads(row["confidence_json"] or "{}")
            explanations = json.loads(row["explanation_json"] or "[]")
        except (TypeError, ValueError):
            certificate, confidence, explanations = {}, {}, []
        return Plan(
            id=row["id"],
            created_at=parse_datetime(row["created_at"]),
            horizon_start=parse_datetime(row["horizon_start"]),
            horizon_end=parse_datetime(row["horizon_end"]),
            objective_value=float(row["objective_value"]),
            solver_status=row["solver_status"],
            allocations=allocations,
            confidence=confidence,
            certificate=certificate,
            explanations=explanations,
        )

    def current(self) -> Plan | None:
        row = self.db.query_one("SELECT id FROM plans ORDER BY created_at DESC LIMIT 1")
        return self.get(row["id"]) if row else None

    def list(self, limit: int = 20) -> list[Plan]:
        rows = self.db.query_all("SELECT id FROM plans ORDER BY created_at DESC LIMIT ?", (max(1, min(100, limit)),))
        return [plan for row in rows if (plan := self.get(row["id"])) is not None]

