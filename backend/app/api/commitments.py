"""Commitment board and ledger endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

from .common import not_found, services_from


router = APIRouter(prefix="/api/commitments", tags=["commitments"])


@router.get("")
def list_commitments(request: Request, status: str | None = None) -> list[dict]:
    return [commitment.to_dict() for commitment in services_from(request).commitments.list(status)]


@router.get("/{commitment_id}")
def get_commitment(commitment_id: str, request: Request) -> dict:
    commitment = services_from(request).commitments.get(commitment_id)
    if commitment is None:
        raise not_found(f"Commitment '{commitment_id}' was not found.", "COMMITMENT_NOT_FOUND")
    return commitment.to_dict()


@router.get("/{commitment_id}/history")
def commitment_history(commitment_id: str, request: Request) -> list[dict]:
    services = services_from(request)
    if services.commitments.get(commitment_id) is None:
        raise not_found(f"Commitment '{commitment_id}' was not found.", "COMMITMENT_NOT_FOUND")
    return services.commitments.history(commitment_id)


@router.post("/{commitment_id}/release")
def release_commitment(commitment_id: str, request: Request, reason: str = "operator_requested") -> dict:
    commitment = services_from(request).commitments.release(commitment_id, reason)
    if commitment is None:
        raise not_found(f"Commitment '{commitment_id}' was not found.", "COMMITMENT_NOT_FOUND")
    return commitment.to_dict()

