"""Catalogue. Public catalogue shows no prices; unit cost is People team only (see views.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import current_user, get_session, get_settings
from app.errors import ApiError
from app.models import Product, User
from app.views import product_detail, product_summary

router = APIRouter(tags=["catalogue"])


@router.get("/products")
def list_products(
    collection: str | None = None,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> list[dict]:
    products = session.scalars(select(Product).where(Product.active.is_(True)).order_by(Product.name)).all()
    if collection:
        products = [p for p in products if collection in (p.collections or [])]
    return [product_summary(p, user) for p in products]


@router.get("/products/{product_id}")
def get_product(
    product_id: int,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    product = session.get(Product, product_id)
    if product is None or not product.active:
        raise ApiError(404, {"message": "Product not found."})
    return product_detail(product, user, settings)
