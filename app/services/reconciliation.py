"""Warehouse updates held for the People team (first-principles.md section 14).

Two kinds of item, both written by the warehouse webhook (services/webhooks.py):

- event_conflict: an event ID came again with different details. The update is not applied, and the
  webhook answers 409.
- tracking_replaced: an order that already has a tracking number got a different one. Nothing is sent to
  the sender or the recipient, and the order keeps its number, until a person approves.

Each new item is surfaced in the outbox to the People team (the Slack path in phase one) and to the
warehouse, as flags are (services/flags.py). Recording is all this build does: no Slack message is sent.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import (
    CHANNEL_PEOPLE_TEAM,
    CHANNEL_WAREHOUSE,
    RECON_APPROVED,
    RECON_DECLINED,
    RECON_EVENT_CONFLICT,
    RECON_OPEN,
    RECON_TRACKING_REPLACED,
)
from app.errors import ApiError
from app.models import Order, ReconciliationItem
from app.services import outbox
from app.services.tracking import check_can_take_tracking, send_tracking_emails


def _surface(session: Session, item: ReconciliationItem) -> None:
    body = "\n".join([item.summary, f"Details: {item.details}"])
    for channel, recipient in ((CHANNEL_PEOPLE_TEAM, "people-team-queue"), (CHANNEL_WAREHOUSE, "warehouse-stub")):
        outbox.enqueue(
            session,
            channel=channel,
            kind="reconciliation",
            recipient=recipient,
            subject=f"Warehouse reconciliation #{item.id}: {item.kind}",
            body=body,
            dedupe_key=f"reconciliation:{item.id}:{channel}",
            order_id=item.order_id,
        )


def open_event_conflict(session: Session, body: Any, *, now: datetime) -> ReconciliationItem:
    """Record a repeated event ID that came with other details. The caller commits and answers 409."""
    order_ref = getattr(body, "order_ref", None)
    summary = (
        f"Warehouse event {body.event_id} came again with different details"
        + (f" for order {order_ref}" if order_ref else f" for SKU {getattr(body, 'sku', '?')}")
        + ". It was not applied. Check with the warehouse which details are right."
    )
    item = ReconciliationItem(
        kind=RECON_EVENT_CONFLICT,
        status=RECON_OPEN,
        summary=summary,
        event_id=body.event_id,
        details=body.model_dump(mode="json"),
        created_at=now,
    )
    session.add(item)
    session.flush()
    _surface(session, item)
    return item


def open_tracking_change(
    session: Session,
    order: Order,
    *,
    tracking_number: str,
    carrier: str,
    event_id: str | None,
    now: datetime,
) -> ReconciliationItem:
    """Record a new tracking number on an order that already has one. Reuses an open item for the same number."""
    check_can_take_tracking(order)
    for item in session.scalars(
        select(ReconciliationItem).where(
            ReconciliationItem.kind == RECON_TRACKING_REPLACED,
            ReconciliationItem.order_id == order.id,
            ReconciliationItem.status == RECON_OPEN,
        )
    ):
        if item.details.get("tracking_number") == tracking_number:
            return item
    summary = (
        f"You have just sent a new tracking number for order {order.ref}: {tracking_number} ({carrier}), "
        f"replacing {order.tracking_number}. No email has gone to the sender or the recipient."
    )
    item = ReconciliationItem(
        kind=RECON_TRACKING_REPLACED,
        status=RECON_OPEN,
        summary=summary,
        event_id=event_id,
        order_id=order.id,
        details={
            "order_ref": order.ref,
            "tracking_number": tracking_number,
            "carrier": carrier,
            "previous_tracking_number": order.tracking_number,
        },
        created_at=now,
    )
    session.add(item)
    session.flush()
    _surface(session, item)
    return item


def decide(
    session: Session,
    item: ReconciliationItem,
    *,
    decider_id: int,
    decision: str,
    note: str | None,
    now: datetime,
) -> ReconciliationItem:
    """The People team's decision. Approve applies a replaced tracking number and sends its emails; decline changes nothing."""
    if item.status != RECON_OPEN:
        raise ApiError(409, {"message": f"This item is already {item.status}."})
    if decision == "approve":
        if item.kind == RECON_EVENT_CONFLICT:
            raise ApiError(
                409,
                {"message": "A conflicting warehouse event is never applied. Decline it to close the item; "
                            "if the change is real, the warehouse sends it under a new event ID."},
            )
        order = item.order
        check_can_take_tracking(order)
        if order.tracking_number != item.details["previous_tracking_number"]:
            raise ApiError(
                409,
                {"message": f"Order {order.ref} has a different tracking number now. Decline this item and check the order."},
            )
        order.tracking_number = item.details["tracking_number"]
        order.carrier = item.details["carrier"]
        send_tracking_emails(
            session, order, tracking_number=item.details["tracking_number"], carrier=item.details["carrier"]
        )
        item.status = RECON_APPROVED
    else:
        item.status = RECON_DECLINED
    item.decided_at = now
    item.decided_by_id = decider_id
    item.decision_note = note
    session.commit()
    return item
