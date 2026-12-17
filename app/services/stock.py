"""Stock rules for phase one: anything in stock can be ordered; more than is held cannot.

first-principles.md section 11: "Quantities above what the warehouse holds cannot be
ordered, and the product page shows 'N in stock'."
"""

from __future__ import annotations

from app.constants import STOCK_IN, STOCK_LOW, STOCK_OUT
from app.models import Variant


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
