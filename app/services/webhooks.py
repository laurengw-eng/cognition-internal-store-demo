"""Warehouse webhook events, processed once per event ID.

Every event that carries an event_id is claimed first: a WebhookEvent row with that ID is written
in the same transaction as the event's effects (tracking emails, outbox rows, stock). The ID is
unique, so a repeat of it is answered 'already processed' and changes nothing: no second
tracking email, no stock change, no second outbox row.

If the event fails (for example an unknown order, or an order that cannot take tracking), the
transaction is rolled back, the ID is not recorded, and a retry is processed normally.

The onboarding webhook uses the same claim (services/onboarding.py). Event IDs must therefore be unique
across all webhooks: the table has one unique event_id column.

Events without an event_id keep the older protection: a tracking event for a tracking number
already on the order sends nothing new (services/tracking.py). Stock events without an ID are
applied again on each call, which is harmless because they set a count rather than add to it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import WebhookEvent
from app.schemas import StockEventIn, TrackingEventIn
from app.services.tracking import apply_stock_update, apply_tracking, find_order

WarehouseEventBody = TrackingEventIn | StockEventIn


def _already_processed(event_id: str) -> dict[str, Any]:
    return {"result": "already_processed", "event_id": event_id, "message": "already processed"}


def _apply(session: Session, body: WarehouseEventBody, now: datetime) -> dict[str, Any]:
    if isinstance(body, TrackingEventIn):
        order = find_order(session, order_ref=body.order_ref)
        if order is None:
            raise ApiError(404, {"message": f"Unknown order: {body.order_ref}"})
        sent = apply_tracking(
            session,
            order=order,
            tracking_number=body.tracking_number,
            carrier=body.carrier,
            now=now,
            commit=False,
        )
        return {"result": "tracking_recorded", "order_ref": order.ref, "messages_recorded": len(sent)}

    variant = apply_stock_update(
        session,
        sku=body.sku,
        on_hand=body.on_hand,
        lead_time_days=body.lead_time_days,
        source="webhook",
        now=now,
        commit=False,
    )
    return {"result": "stock_recorded", "sku": variant.sku, "on_hand": variant.on_hand}


def process_once(
    session: Session,
    *,
    event_id: str | None,
    event_type: str,
    now: datetime,
    apply: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    """Run `apply` once per event ID. Shared by every webhook (warehouse, onboarding).

    `apply` writes its effects without committing. The claim row and those effects commit together,
    or, if `apply` raises, both roll back so the sender can retry.
    """
    claim: WebhookEvent | None = None
    if event_id:
        if session.scalar(select(WebhookEvent.id).where(WebhookEvent.event_id == event_id)) is not None:
            return _already_processed(event_id)
        claim = WebhookEvent(event_id=event_id, event_type=event_type, result="", received_at=now)
        session.add(claim)
        try:
            session.flush()  # the unique event_id catches a concurrent repeat of the same event
        except IntegrityError:
            session.rollback()
            return _already_processed(event_id)

    try:
        response = apply()
    except Exception:
        session.rollback()  # nothing of a failed event is kept, including its claim
        raise

    if claim is not None:
        claim.result = response["result"]
    session.commit()
    return response


def handle_warehouse_event(session: Session, body: WarehouseEventBody, *, now: datetime) -> dict[str, Any]:
    """Apply one warehouse event once. Returns the response body; raises ApiError when the event fails."""
    return process_once(
        session,
        event_id=body.event_id,
        event_type=body.type,
        now=now,
        apply=lambda: _apply(session, body, now),
    )
