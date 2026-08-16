"""Commitment creation, health events, and append-only hash-chain ledger."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from ..db import Database
from ..domain.models import Commitment, Plan, Product
from ..utils import canonical_json, parse_datetime, sha256_json, stable_id, utc_now
from .contacts import ContactService
from .forecaster import CapacityForecaster


class CommitmentService:
    def __init__(self, db: Database, contacts: ContactService, forecaster: CapacityForecaster) -> None:
        self.db = db
        self.contacts = contacts
        self.forecaster = forecaster

    def publish(self, plan: Plan, products: list[Product]) -> list[Commitment]:
        products_by_id = {product.id: product for product in products}
        commitments: list[Commitment] = []
        for product_id, confidence in plan.confidence.items():
            product = products_by_id.get(product_id)
            if not product or confidence < product.required_confidence:
                continue
            allocations = [allocation for allocation in plan.allocations if allocation.product_id == product_id]
            if not allocations:
                continue
            chain: list[dict[str, Any]] = []
            for allocation in sorted(allocations, key=lambda item: (0 if item.role == "primary" else 1, item.order_index)):
                contact = self.contacts.get(allocation.contact_id)
                if contact is None:
                    continue
                station = self.contacts.get_station(contact.station_id)
                chain.append(
                    {
                        "contact_id": contact.id,
                        "station_id": station["id"],
                        "station": station["name"],
                        "aos": contact.aos.isoformat(),
                        "los": contact.los.isoformat(),
                        "role": allocation.role,
                        "committed_bytes": allocation.committed_bytes,
                        "flex_bytes": allocation.flex_bytes,
                    }
                )
            if not chain:
                continue
            commitment_id = stable_id("CMT", plan.id, product_id, length=10)
            previous = self.db.query_one("SELECT hash FROM commitment_events ORDER BY id DESC LIMIT 1")
            prev_hash = previous["hash"] if previous else ""
            payload = {
                "product_id": product_id,
                "plan_id": plan.id,
                "promised_confidence": confidence,
                "contact_chain": chain,
            }
            event_hash = self._event_hash(prev_hash, payload)
            commitment = Commitment(
                id=commitment_id,
                product_id=product_id,
                plan_id=plan.id,
                promised_by=min(parse_datetime(item["los"]) for item in chain),
                promised_confidence=confidence,
                current_confidence=confidence,
                contact_chain=chain,
                prev_hash=prev_hash,
                event_hash=event_hash,
            )
            self.db.execute(
                "INSERT OR REPLACE INTO commitments(id,product_id,plan_id,promised_by,promised_confidence,current_confidence,contact_chain_json,status,prev_hash,event_hash) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    commitment.id,
                    commitment.product_id,
                    commitment.plan_id,
                    commitment.promised_by.isoformat(),
                    commitment.promised_confidence,
                    commitment.current_confidence,
                    self.db.dumps(commitment.contact_chain),
                    commitment.status,
                    commitment.prev_hash,
                    commitment.event_hash,
                ),
            )
            self.db.execute(
                "INSERT INTO commitment_events(commitment_id,at,event_type,payload_json,hash,prev_hash) VALUES(?,?,?,?,?,?)",
                (commitment.id, utc_now().isoformat(), "commitment.created", self.db.dumps(payload), event_hash, prev_hash),
            )
            self.db.execute(
                "INSERT INTO domain_events(at,type,payload_json) VALUES(?,?,?)",
                (utc_now().isoformat(), "commitment.created", self.db.dumps({"commitment_id": commitment.id, **payload})),
            )
            commitments.append(commitment)
        return commitments

    @staticmethod
    def _event_hash(prev_hash: str, payload: dict[str, Any]) -> str:
        return sha256_json({"prev_hash": prev_hash, "event": payload})

    def get(self, commitment_id: str) -> Commitment | None:
        row = self.db.query_one("SELECT * FROM commitments WHERE id=?", (commitment_id,))
        if row is None:
            return None
        try:
            chain = json.loads(row["contact_chain_json"] or "[]")
        except (TypeError, ValueError):
            chain = []
        return Commitment(
            id=row["id"],
            product_id=row["product_id"],
            plan_id=row["plan_id"],
            promised_by=parse_datetime(row["promised_by"]),
            promised_confidence=float(row["promised_confidence"]),
            current_confidence=float(row["current_confidence"]),
            contact_chain=chain,
            status=row["status"],
            prev_hash=row["prev_hash"],
            event_hash=row["event_hash"],
        )

    def list(self, status: str | None = None) -> list[Commitment]:
        if status:
            rows = self.db.query_all("SELECT id FROM commitments WHERE status=? ORDER BY promised_by", (status,))
        else:
            rows = self.db.query_all("SELECT id FROM commitments ORDER BY promised_by")
        return [commitment for row in rows if (commitment := self.get(row["id"])) is not None]

    def history(self, commitment_id: str) -> list[dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM commitment_events WHERE commitment_id=? ORDER BY id", (commitment_id,))
        result = []
        for row in rows:
            try:
                payload = json.loads(row["payload_json"] or "{}")
            except (TypeError, ValueError):
                payload = {}
            result.append(
                {
                    "id": row["id"],
                    "commitment_id": row["commitment_id"],
                    "at": row["at"],
                    "event_type": row["event_type"],
                    "payload": payload,
                    "hash": row["hash"],
                    "prev_hash": row["prev_hash"],
                }
            )
        return result

    def release(self, commitment_id: str, reason: str = "operator_requested") -> Commitment | None:
        commitment = self.get(commitment_id)
        if commitment is None:
            return None
        self._append_event(commitment, "commitment.released", {"reason": reason})
        self.db.execute("UPDATE commitments SET status=? WHERE id=?", ("released", commitment_id))
        return self.get(commitment_id)

    def health_check(self, confidence: dict[str, float]) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for commitment in self.list(status="open"):
            current = float(confidence.get(commitment.product_id, commitment.current_confidence))
            self.db.execute("UPDATE commitments SET current_confidence=? WHERE id=?", (current, commitment.id))
            if current < commitment.promised_confidence:
                payload = {
                    "current_confidence": current,
                    "promised_confidence": commitment.promised_confidence,
                    "delta": round(current - commitment.promised_confidence, 6),
                }
                self._append_event(commitment, "commitment.at_risk", payload)
                events.append({"commitment_id": commitment.id, "event_type": "commitment.at_risk", **payload})
        return events

    def mark_result(self, commitment_id: str, met: bool, payload: dict[str, Any] | None = None) -> Commitment | None:
        commitment = self.get(commitment_id)
        if commitment is None:
            return None
        status = "met" if met else "missed"
        self._append_event(commitment, f"commitment.{status}", payload or {})
        self.db.execute("UPDATE commitments SET status=? WHERE id=?", (status, commitment_id))
        return self.get(commitment_id)

    def _append_event(self, commitment: Commitment, event_type: str, payload: dict[str, Any]) -> None:
        previous = self.db.query_one("SELECT hash FROM commitment_events ORDER BY id DESC LIMIT 1")
        prev_hash = previous["hash"] if previous else ""
        event_hash = self._event_hash(prev_hash, payload)
        self.db.execute(
            "INSERT INTO commitment_events(commitment_id,at,event_type,payload_json,hash,prev_hash) VALUES(?,?,?,?,?,?)",
            (commitment.id, utc_now().isoformat(), event_type, self.db.dumps(payload), event_hash, prev_hash),
        )
        self.db.execute(
            "INSERT INTO domain_events(at,type,payload_json) VALUES(?,?,?)",
            (utc_now().isoformat(), event_type, self.db.dumps({"commitment_id": commitment.id, **payload})),
        )
        self.db.execute("UPDATE commitments SET prev_hash=?,event_hash=? WHERE id=?", (prev_hash, event_hash, commitment.id))
