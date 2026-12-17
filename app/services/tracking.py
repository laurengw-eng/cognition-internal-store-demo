"""Tracking and warehouse stock updates.

When the warehouse sends a tracking number for an order that has none, the sender and the recipient
each get a tracking email, recorded in the outbox. A repeated tracking number sends nothing new.

A different number on an order that already has one is not applied here. It is a reconciliation item
for the People team and the warehouse, and nothing is sent until a person approves it (first-principles.md
section 14, rule 4; services/reconciliation.py).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import ORDER_PLACED, ORDER_SHIPPED
from app.db import utcnow
from app.errors import ApiError
from app.models import Order, OutboxMessage, Variant, WarehouseEvent
from app.services import outbox


def find_order(session: Session, order_ref: str | None = None, order_id: int | None = None) -> Order | None:
    if order_id is not None:
        return session.get(Order, order_id)
    if order_ref:
        return session.scalar(select(Order).where(Order.ref == order_ref))
    return None


def check_can_take_tracking(order: Order) -> None:
    if order.status not in (ORDER_PLACED, ORDER_SHIPPED):
        raise ApiError(409, {"message": f"Order {order.ref} is {order.status}; tracking cannot be added."})


def replaces_tracking(order: Order, tracking_number: str) -> bool:
    """True when the order already has a different tracking number (section 14, rule 4)."""
    return order.tracking_number is not None and order.tracking_number != tracking_number


def send_tracking_emails(session: Session, order: Order, *, tracking_number: str, carrier: str) -> list[OutboxMessage]:
    """Record one tracking email to the sender and one to the recipient. Repeats of the same number are skipped."""
    subject = f"Tracking for order {order.ref}"
    body = (
        f"Order {order.ref} has been shipped with {carrier}.\n"
        f"Tracking number: {tracking_number}\n"
        f"Needed by {order.date_needed.isoformat()}."
    )
    sent: list[OutboxMessage] = []
    for role, contact in (("sender", order.sender_email), ("recipient", order.recipient_contact)):
        message, created = outbox.notify_contact(
            session,
            order,
            contact=contact,
            role=role,
            kind="tracking",
            subject=subject,
            body=body,
            key_extra=tracking_number,
        )
        if created:
            sent.append(message)
    return sent


def apply_tracking(
    session: Session,
    *,
    order: Order,
    tracking_number: str,
    carrier: str,
    now: datetime | None = None,
    commit: bool = True,
) -> list[OutboxMessage]:
    """Store the tracking number and email sender and recipient. Returns the messages recorded now.

    commit=False leaves the transaction open, so the webhook can record its event ID in the same one.
    Refuses a different number on an order that has one: that goes to reconciliation instead.
    """
    now = now or utcnow()
    if order.tracking_number == tracking_number:
        return []  # repeat delivery of the same tracking number
    if replaces_tracking(order, tracking_number):
        raise ApiError(
            409,
            {"message": f"Order {order.ref} already has tracking number {order.tracking_number}; "
                        "a different one is a reconciliation item, not a tracking update."},
        )
    check_can_take_tracking(order)

    order.tracking_number = tracking_number
    order.carrier = carrier
    order.shipped_at = now
    order.status = ORDER_SHIPPED

    sent = send_tracking_emails(session, order, tracking_number=tracking_number, carrier=carrier)
    if commit:
        session.commit()
    return sent


def apply_stock_update(
    session: Session,
    *,
    sku: str,
    on_hand: int,
    lead_time_days: int | None,
    source: str,
    now: datetime | None = None,
    commit: bool = True,
) -> Variant:
    """The vendor's count is the truth for availability (first-principles.md section 9)."""
    now = now or utcnow()
    variant = session.scalar(select(Variant).where(Variant.sku == sku))
    if variant is None:
        raise ApiError(404, {"message": f"Unknown SKU: {sku}"})
    variant.on_hand = on_hand
    if lead_time_days is not None:
        variant.lead_time_days = lead_time_days
    session.add(
        WarehouseEvent(
            sku=sku,
            on_hand=on_hand,
            lead_time_days=lead_time_days,
            source=source,
            received_at=now,
        )
    )
    if commit:
        session.commit()
    return variant
