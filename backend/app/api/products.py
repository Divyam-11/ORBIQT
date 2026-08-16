"""Products CRUD."""

from __future__ import annotations

from fastapi import APIRouter, Request, status

from ..domain.models import Product
from ..utils import stable_id, utc_now
from .common import not_found, services_from
from .schemas import ProductCreate, ProductPatch


router = APIRouter(prefix="/api/products", tags=["products"])


@router.get("")
def list_products(request: Request, state: str | None = None) -> list[dict]:
    return [product.to_dict() for product in services_from(request).products.list(state)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate, request: Request) -> dict:
    services = services_from(request)
    product_id = payload.id or stable_id("PRD", payload.name, payload.deadline.isoformat(), utc_now().isoformat(), length=10)
    if services.products.get(product_id):
        raise ValueError(f"Product '{product_id}' already exists.")
    product = Product(
        id=product_id,
        name=payload.name,
        satellite_norad=payload.satellite_norad,
        size_bytes=payload.size_bytes,
        created_at=payload.created_at or utc_now(),
        deadline=payload.deadline,
        priority=payload.priority,
        required_confidence=payload.required_confidence,
        splittable=payload.splittable,
        progressive=payload.progressive,
        min_useful_fraction=payload.min_useful_fraction,
        eligible_stations=payload.eligible_stations,
    )
    services.products.save(product)
    return product.to_dict()


@router.get("/{product_id}")
def get_product(product_id: str, request: Request) -> dict:
    product = services_from(request).products.get(product_id)
    if product is None:
        raise not_found(f"Product '{product_id}' was not found.", "PRODUCT_NOT_FOUND")
    return product.to_dict()


@router.patch("/{product_id}")
def patch_product(product_id: str, payload: ProductPatch, request: Request) -> dict:
    services = services_from(request)
    product = services.products.get(product_id)
    if product is None:
        raise not_found(f"Product '{product_id}' was not found.", "PRODUCT_NOT_FOUND")
    updates = payload.model_dump(exclude_unset=True)
    for key, value in updates.items():
        if key == "deadline" and value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=product.deadline.tzinfo)
        if hasattr(product, key):
            setattr(product, key, value)
    product.__post_init__()
    services.products.save(product)
    return product.to_dict()


@router.delete("/{product_id}")
def delete_product(product_id: str, request: Request) -> dict:
    if not services_from(request).products.delete(product_id):
        raise not_found(f"Product '{product_id}' was not found.", "PRODUCT_NOT_FOUND")
    return {"deleted": True, "product_id": product_id}

