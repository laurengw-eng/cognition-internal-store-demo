"""Stock rules for phase one: anything in stock can be ordered; more than is held cannot.

first-principles.md section 11: "Quantities above what the warehouse holds cannot be
ordered, and the product page shows 'N in stock'."
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import STOCK_IN, STOCK_LOW, STOCK_OUT
from app.errors import ApiError
from app.models import OfficeStock, Variant


def stock_state(variant: Variant, low_threshold: int) -> str:
    if variant.available <= 0:
        return STOCK_OUT
    if variant.available < low_threshold:
        return STOCK_LOW
    return STOCK_IN


def in_stock_message(variant: Variant, quantity: int) -> str | None:
    """Return the short 'N in stock' message when `quantity` is more than is available, else None."""
    if quantity <= variant.available:
        return None
    return f"{max(variant.available, 0)} in stock"


def reserve(variant: Variant, quantity: int) -> None:
    variant.reserved += quantity


def release(variant: Variant, quantity: int) -> None:
    variant.reserved = max(0, variant.reserved - quantity)


# ---- office stock (on-site kit assembly) -------------------------------------------------
# STUB: office stock is sample data (seed.py). The owner's brief has no office inventory feed yet.


def office_available(session: Session, office_id: int, sku: str) -> int:
    row = session.scalar(select(OfficeStock).where(OfficeStock.office_id == office_id, OfficeStock.sku == sku))
    return row.available if row is not None else 0


def reserve_office(session: Session, office_id: int, sku: str, quantity: int) -> None:
    row = session.scalar(select(OfficeStock).where(OfficeStock.office_id == office_id, OfficeStock.sku == sku))
    if row is None:
        raise ApiError(409, {"message": f"{sku} is not held at this office."})
    row.reserved += quantity


def release_office(session: Session, office_id: int, sku: str, quantity: int) -> None:
    row = session.scalar(select(OfficeStock).where(OfficeStock.office_id == office_id, OfficeStock.sku == sku))
    if row is not None:
        row.reserved = max(0, row.reserved - quantity)
