"""Carts, order placement and cancellation.

Placement checks, in this order (each failure is recorded as a rejected order):
  1. Office rule: only People team users may send to an office address.
  2. Date needed: not sooner than the ship window allows, in business days (owner's answer 1, 17 Dec 2026).
  3. Stock: no line may be more than is available ("N in stock").
Then the order is placed, or flagged when a product total is above the threshold.
The ship window's breakdown is returned on the order, on a too-soon rejection, and on the cart (first-principles.md section 24).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import (
    FLAG_DECLINED,
    FULFIL_ON_SITE,
    FLAG_PENDING,
    ORDER_CANCELLED,
    ORDER_FLAGGED,
    ORDER_PLACED,
    ORDER_REJECTED,
    ROLE_PEOPLE_TEAM,
)
from app.db import utcnow
from app.errors import ApiError
from app.models import Cart, CartLine, Office, Order, OrderLine, User, Variant
from app.services import flags, ledger, outbox
from app.services.business_days import countries_for
from app.services.shipping import cancel_cutoff_for, earliest_date_needed, restock_days, ship_by_for, ship_window_breakdown
from app.services.stock import in_stock_message, release, release_office, reserve

OFFICE_PURPOSE_QUESTION = "What is this for, who is it for, and which event or team needs it?"


def normalise_address(address: str) -> str:
    """Lower-case, no punctuation, single spaces. Used to match an address to an office."""
    cleaned = re.sub(r"[^a-z0-9 ]+", " ", address.lower())
    return " ".join(cleaned.split())


def is_office_delivery(session: Session, address: str, location_type: str) -> bool:
    """True when the location type says office, or the address is one of our offices."""
    if location_type == "office":
        return True
    key = normalise_address(address)
    return session.scalar(select(Office.id).where(Office.address_key == key)) is not None


def sender_defaults(user: User) -> dict[str, Any]:
    return {
        "name": user.name,
        "email": user.email,
        "team": user.team,
        "office": user.office.name if user.office else None,
    }


# ---- carts -------------------------------------------------------------------------------


def cart_ship_window(cart: Cart, settings: Settings) -> dict[str, int]:
    """The ship window's breakdown for a cart. An item in stock needs no restock (0). An item that is out of stock
    shows its restock time from the store's copy of the warehouse figure (refreshed from the API), so the cart can
    say when it could ship. Such a cart cannot be placed until the item is in stock."""
    restock = restock_days(
        [0 if in_stock_message(line.variant, line.quantity) is None else line.variant.lead_time_days for line in cart.lines]
    )
    return ship_window_breakdown(settings, restock)


def resolve_lines(session: Session, lines: list[dict[str, Any]]) -> list[tuple[Variant, int]]:
    """Turn [{sku, quantity}] into [(variant, quantity)]. Repeated SKUs are added together."""
    merged: dict[str, int] = {}
    for line in lines:
        merged[line["sku"]] = merged.get(line["sku"], 0) + line["quantity"]
    variants = {v.sku: v for v in session.scalars(select(Variant).where(Variant.sku.in_(list(merged))))}
    unknown = sorted(sku for sku in merged if sku not in variants)
    if unknown:
        raise ApiError(422, {"message": f"Unknown SKU: {', '.join(unknown)}"})
    return [(variants[sku], qty) for sku, qty in merged.items() if qty > 0]


def create_cart(session: Session, user: User, lines: list[dict[str, Any]], now: datetime | None = None) -> Cart:
    cart = Cart(user_id=user.id, created_at=now or utcnow())
    session.add(cart)
    cart.lines = [CartLine(variant=v, quantity=q) for v, q in resolve_lines(session, lines)]
    session.commit()
    return cart


def replace_cart_lines(session: Session, cart: Cart, user: User, lines: list[dict[str, Any]]) -> Cart:
    if cart.user_id != user.id:
        raise ApiError(403, {"message": "That cart belongs to someone else."})
    resolved = resolve_lines(session, lines)  # validate before touching the cart
    cart.lines.clear()
    session.flush()
    cart.lines = [CartLine(variant=v, quantity=q) for v, q in resolved]
    session.commit()
    return cart


# ---- placement ---------------------------------------------------------------------------


def assign_ref(order: Order) -> None:
    order.ref = f"MRC-{2000 + order.id}"


def _reject(
    session: Session,
    order: Order,
    *,
    reason: str,
    message: str | None = None,
    purpose_question: str | None = None,
    extra: dict[str, Any] | None = None,
) -> None:
    order.status = ORDER_REJECTED
    order.rejection_reason = reason
    order.purpose_question = purpose_question
    session.commit()
    body: dict[str, Any] = {
        "status": ORDER_REJECTED,
        "order_ref": order.ref,
        "message": message or reason,
        "reason": reason,
        **(extra or {}),
    }
    if purpose_question:
        body["purpose_question"] = purpose_question
    raise ApiError(422, body)


def place_order(
    session: Session,
    *,
    user: User,
    cart: Cart,
    sender: dict[str, Any],
    recipient: dict[str, Any],
    date_needed: date,
    purpose: str | None,
    headcount: int | None,
    settings: Settings,
    now: datetime | None = None,
) -> Order:
    """Place the cart as an order. Raises ApiError(422) with status 'rejected' when a check fails."""
    now = now or utcnow()
    if cart.user_id != user.id:
        raise ApiError(403, {"message": "That cart belongs to someone else."})
    if not cart.lines:
        raise ApiError(422, {"message": "Your cart is empty."})

    per_variant: dict[int, tuple[Variant, int]] = {}
    for line in cart.lines:
        variant, qty = per_variant.get(line.variant_id, (line.variant, 0))
        per_variant[line.variant_id] = (variant, qty + line.quantity)

    order = Order(
        status=ORDER_REJECTED,  # set properly below
        placed_by_id=user.id,
        placed_by_role=user.role,
        created_at=now,
        sender_name=sender["name"],
        sender_email=sender["email"],
        sender_team=sender["team"],
        sender_office=sender.get("office"),
        recipient_name=recipient["name"],
        recipient_address=recipient["address"],
        recipient_city=recipient["city"],
        recipient_location_type=recipient["location_type"],
        recipient_contact=recipient["contact"],
        recipient_country=recipient.get("country"),
        date_needed=date_needed,
        purpose=purpose,
        headcount=headcount,
    )
    session.add(order)
    session.flush()
    assign_ref(order)
    for variant, qty in per_variant.values():
        order.lines.append(OrderLine(variant=variant, quantity=qty, unit_cost_cents=variant.unit_cost_cents))
    order.to_office = is_office_delivery(session, recipient["address"], recipient["location_type"])

    # 1. Office rule (first-principles.md section 11).
    if order.to_office and user.role != ROLE_PEOPLE_TEAM:
        _reject(
            session,
            order,
            reason="Only the People team can send merch to an office address.",
            purpose_question=OFFICE_PURPOSE_QUESTION,
        )

    # 2. Date needed: the schedule must fit, counted in business days over the origin's and destination's holidays.
    countries = countries_for(settings.origin_country, recipient.get("country") or settings.origin_country)
    earliest = earliest_date_needed(now.date(), settings, countries)
    if date_needed < earliest:
        _reject(
            session,
            order,
            reason=f"The date needed is too soon. The earliest is {earliest.isoformat()}.",
            extra={"earliest_date_needed": earliest.isoformat(), "ship_window": ship_window_breakdown(settings)},
        )

    # 3. Stock: anything in stock can be ordered; more than is held cannot.
    for variant, qty in per_variant.values():
        message = in_stock_message(variant, qty)
        if message:
            _reject(
                session,
                order,
                message=message,
                reason=f"{variant.product.name} {variant.colour or ''} {variant.size or ''} ({variant.sku}): {message}".replace("  ", " ").strip(),
            )

    # Accepted: reserve stock, schedule shipping, then place or flag.
    for variant, qty in per_variant.values():
        reserve(variant, qty)
    order.total_cost_cents = sum(line.unit_cost_cents * line.quantity for line in order.lines)
    order.placed_at = now
    order.ship_by = ship_by_for(date_needed, settings, countries)
    order.cancel_cutoff = cancel_cutoff_for(order.ship_by)
    order.ship_window = ship_window_breakdown(settings)  # every line is in stock (check 3), so no restock

    quantities: dict[str, int] = {}
    for variant, qty in per_variant.values():
        quantities[variant.product.name] = quantities.get(variant.product.name, 0) + qty
    breaches = flags.breaches_for(quantities, settings.flag_threshold)
    if breaches:
        order.status = ORDER_FLAGGED
        flags.open_flag(
            session,
            order,
            breaches=breaches,
            threshold=settings.flag_threshold,
            now=now,
            settings=settings,
        )
    else:
        order.status = ORDER_PLACED
        ledger.write_charges(session, order, now=now)
        emit_receipts(session, order)

    session.delete(cart)
    session.commit()
    return order


def emit_receipts(session: Session, order: Order) -> None:
    """Receipt to the sender and to the recipient, at placement (or at approval for flagged orders)."""
    lines = "\n".join(
        f"- {line.quantity} x {line.variant.product.name} {line.variant.colour or ''} {line.variant.size or ''}".replace("  ", " ").rstrip()
        for line in order.lines
    )
    cutoff = order.cancel_cutoff.strftime("%d %b %Y") if order.cancel_cutoff else "n/a"
    body = (
        f"Order {order.ref}\n{lines}\n"
        f"Needed by {order.date_needed.isoformat()}. Tracking details will follow by email.\n"
        f"Cancel free within 5 minutes of placing it, or until {cutoff}."
    )
    subject = f"Receipt for order {order.ref}"
    outbox.notify_contact(session, order, contact=order.sender_email, role="sender", kind="receipt", subject=subject, body=body)
    outbox.notify_contact(session, order, contact=order.recipient_contact, role="recipient", kind="receipt", subject=subject, body=body)


# ---- cancellation ------------------------------------------------------------------------


def in_cancel_window(order: Order, now: datetime, settings: Settings) -> bool:
    """Free within `free_cancel_minutes` of placing; after that, until the cut-off."""
    if order.placed_at and now <= order.placed_at + timedelta(minutes=settings.free_cancel_minutes):
        return True
    return bool(order.cancel_cutoff and now < order.cancel_cutoff)


def cancel_order(session: Session, *, order: Order, user: User, settings: Settings, now: datetime | None = None) -> Order:
    """Cancel inside the window: release the stock, close any open flag, reverse the budget charges.

    Cancelling an order that is already cancelled changes nothing and returns it (idempotent).
    """
    now = now or utcnow()
    if user.role != ROLE_PEOPLE_TEAM and order.placed_by_id != user.id:
        raise ApiError(403, {"message": "You can only cancel your own orders."})
    if order.status == ORDER_CANCELLED:
        return order
    if order.status not in (ORDER_PLACED, ORDER_FLAGGED):
        raise ApiError(409, {"message": f"An order that is {order.status} cannot be cancelled."})
    if not in_cancel_window(order, now, settings):
        raise ApiError(
            409,
            {
                "message": "The cancel window has closed.",
                "cancel_cutoff": order.cancel_cutoff.isoformat() if order.cancel_cutoff else None,
            },
        )
    for line in order.lines:
        if order.fulfilment == FULFIL_ON_SITE:
            release_office(session, order.office_for_kit.id, line.variant.sku, line.quantity)  # on-site kit
        else:
            release(line.variant, line.quantity)
    if order.flag is not None and order.flag.status == FLAG_PENDING:
        # Close the People team's open flag, so it cannot approve an order that was cancelled.
        order.flag.status = FLAG_DECLINED
        order.flag.decided_at = now
        order.flag.decision_note = "Cancelled by the orderer before a decision."
    order.status = ORDER_CANCELLED
    order.cancelled_at = now
    ledger.reverse_charges(session, order, now=now)
    outbox.notify_contact(
        session,
        order,
        contact=order.sender_email,
        role="sender",
        kind="cancellation",
        subject=f"Order {order.ref} cancelled",
        body=f"Order {order.ref} has been cancelled and its stock released.",
    )
    session.commit()
    return order
