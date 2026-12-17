"""Shapes what each signed-in user may see. The rules are checked here, in one place.

- Prices: none on the public catalogue. Unit cost and order totals: People team only.
- Stock: every role sees "N in stock" and, when out, the lead time and substitute.
- Conference gear: members see counts only (first-principles.md section 6).
"""

from __future__ import annotations

from typing import Any

from app.config import Settings
from app.constants import (
    GEAR_CONFERENCE,
    ROLE_MEMBER,
    ROLE_PEOPLE_TEAM,
    STOCK_OUT,
)
from app.models import Cart, Flag, Order, Product, User, Variant
from app.services.orders import sender_defaults
from app.services.stock import in_stock_message, stock_state


def _is_people_team(user: User) -> bool:
    return user.role == ROLE_PEOPLE_TEAM


def variant_out(variant: Variant, user: User, settings: Settings) -> dict[str, Any]:
    state = stock_state(variant, settings.low_stock_threshold)
    out: dict[str, Any] = {
        "id": variant.id,
        "sku": variant.sku,
        "colour": variant.colour,
        "size": variant.size,
        "available": max(variant.available, 0),
        "status": state,
        "message": f"{max(variant.available, 0)} in stock",
    }
    if state == STOCK_OUT:
        out["lead_time_days"] = variant.lead_time_days
        out["substitute_sku"] = variant.substitute_sku
    if _is_people_team(user):
        out["unit_cost_cents"] = variant.unit_cost_cents
    return out


def product_summary(product: Product, user: User) -> dict[str, Any]:
    counts_only = product.gear_class == GEAR_CONFERENCE and user.role == ROLE_MEMBER
    available = sum(max(v.available, 0) for v in product.variants)
    out: dict[str, Any] = {
        "id": product.id,
        "slug": product.slug,
        "name": product.name,
        "gear_class": product.gear_class,
        "available_total": available,
        "in_stock": available > 0,
        "counts_only": counts_only,
    }
    if not counts_only:
        out.update({"collections": product.collections, "size_kind": product.size_kind, "image_url": product.image_url})
    return out


def product_detail(product: Product, user: User, settings: Settings) -> dict[str, Any]:
    out = product_summary(product, user)
    if out["counts_only"]:
        return out
    out["description"] = product.description
    out["variants"] = [variant_out(v, user, settings) for v in product.variants]
    return out


def cart_out(cart: Cart) -> dict[str, Any]:
    lines = []
    for line in cart.lines:
        variant = line.variant
        lines.append(
            {
                "sku": variant.sku,
                "product": variant.product.name,
                "colour": variant.colour,
                "size": variant.size,
                "quantity": line.quantity,
                "available": max(variant.available, 0),
                "warning": in_stock_message(variant, line.quantity),
            }
        )
    return {
        "id": cart.id,
        "lines": lines,
        "item_count": sum(line["quantity"] for line in lines),
        "can_place": bool(lines) and all(line["warning"] is None for line in lines),
    }


def order_out(order: Order, user: User, settings: Settings) -> dict[str, Any]:
    show_cost = _is_people_team(user)
    lines = []
    for line in order.lines:
        item: dict[str, Any] = {
            "sku": line.variant.sku,
            "product": line.variant.product.name,
            "colour": line.variant.colour,
            "size": line.variant.size,
            "quantity": line.quantity,
        }
        if show_cost:
            item["unit_cost_cents"] = line.unit_cost_cents
        lines.append(item)
    out: dict[str, Any] = {
        "id": order.id,
        "ref": order.ref,
        "status": order.status,
        "placed_at": order.placed_at.isoformat() if order.placed_at else None,
        "date_needed": order.date_needed.isoformat(),
        "ship_by": order.ship_by.isoformat() if order.ship_by else None,
        "cancel_cutoff": order.cancel_cutoff.isoformat() if order.cancel_cutoff else None,
        "cancel_free_minutes": settings.free_cancel_minutes,
        "sender": {
            "name": order.sender_name,
            "email": order.sender_email,
            "team": order.sender_team,
            "office": order.sender_office,
        },
        "recipient": {
            "name": order.recipient_name,
            "address": order.recipient_address,
            "city": order.recipient_city,
            "location_type": order.recipient_location_type,
            "contact": order.recipient_contact,
        },
        "to_office": order.to_office,
        "purpose": order.purpose,
        "headcount": order.headcount,
        "tracking_number": order.tracking_number,
        "carrier": order.carrier,
        "shipped_at": order.shipped_at.isoformat() if order.shipped_at else None,
        "cancelled_at": order.cancelled_at.isoformat() if order.cancelled_at else None,
        "rejection_reason": order.rejection_reason,
        "purpose_question": order.purpose_question,
        "lines": lines,
    }
    if show_cost:
        out["total_cost_cents"] = order.total_cost_cents
    if order.flag is not None:
        out["flag"] = {"id": order.flag.id, "status": order.flag.status}
    return out


def flag_out(flag: Flag, user: User) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": flag.id,
        "order_ref": flag.order.ref,
        "status": flag.status,
        "threshold": flag.threshold,
        "breaches": flag.breaches,
        "context": flag.context,
        "created_at": flag.created_at.isoformat(),
        "decided_at": flag.decided_at.isoformat() if flag.decided_at else None,
        "decision_note": flag.decision_note,
    }
    return out


def me_out(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "team": user.team,
        "office": user.office.name if user.office else None,
        "sender_defaults": sender_defaults(user),
    }
