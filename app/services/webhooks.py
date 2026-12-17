"""Warehouse webhook events, processed once per event ID.

Every event that carries an event_id is claimed first: a WebhookEvent row with that ID is written
in the same transaction as the event's effects (tracking records, outbox rows, stock). The ID is
unique, so a repeat of it is answered without a second effect. The details decide the answer
(first-principles.md section 14, rules 1 and 2):

- Same ID, identical details: 200 'duplicate'. Nothing is sent and nothing changes.
- Same ID, different details: 409. Nothing is applied. A reconciliation item goes to the People team
  and the warehouse (services/reconciliation.py).

The details are kept as a sha256 fingerprint on the claim (payload_hash). A claim made before the
fingerprint was kept has none, so a repeat of it is answered 'duplicate' without a details check.

If the event fails (for example an unknown order, or an order that cannot take tracking), the
transaction is rolled back, the ID is not recorded, and a retry is processed normally.

The onboarding webhook uses the same claim (services/onboarding.py) without the details check: its
repeats are answered 'already_processed'. Event IDs must be unique across all webhooks, because the
table has one unique event_id column.

Events without an event_id keep the older protection: a tracking number already on the order sends
nothing new, and a different one goes to reconciliation (services/tracking.py). Stock events without
an ID are applied again on each call, which is harmless because they set a count rather than add to it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import WebhookEvent
from app.schemas import StockEventIn, TrackingEventIn
from app.services import reconciliation
from app.services.tracking import apply_stock_update, apply_tracking, find_order, replaces_tracking

WarehouseEventBody = TrackingEventIn | StockEventIn

RESULT_DUPLICATE = "duplicate"
RESULT_ALREADY_PROCESSED = "already_processed"


def payload_fingerprint(body: WarehouseEventBody) -> str:
    """sha256 of the event's fields, without its ID. Two events with the same fingerprint have the same details."""
    details = body.model_dump(mode="json", exclude={"event_id"})
    return hashlib.sha256(json.dumps(details, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _repeat(event_id: str, result: str) -> dict[str, Any]:
    if result == RESULT_DUPLICATE:
        return {"result": RESULT_DUPLICATE, "event_id": event_id, "message": "duplicate: same event and details, nothing changed"}
    return {"result": RESULT_ALREADY_PROCESSED, "event_id": event_id, "message": "already processed"}


def _answer_repeat(
    session: Session,
    event_id: str,
    *,
    payload_hash: str | None,
    repeat_result: str,
    on_conflict: Callable[[], Any] | None,
) -> dict[str, Any]:
    existing = session.scalar(select(WebhookEvent).where(WebhookEvent.event_id == event_id))
    if (
        on_conflict is not None
        and payload_hash is not None
        and existing is not None
        and existing.payload_hash is not None
        and existing.payload_hash != payload_hash
    ):
        on_conflict()  # records the conflict and raises; the event is not applied
    return _repeat(event_id, repeat_result)


def _apply(session: Session, body: WarehouseEventBody, now: datetime) -> dict[str, Any]:
    if isinstance(body, TrackingEventIn):
        order = find_order(session, order_ref=body.order_ref)
        if order is None:
            raise ApiError(404, {"message": f"Unknown order: {body.order_ref}"})
        if replaces_tracking(order, body.tracking_number):
            item = reconciliation.open_tracking_change(
                session,
                order,
                tracking_number=body.tracking_number,
                carrier=body.carrier,
                event_id=body.event_id,
                now=now,
            )
            return {
                "result": "tracking_flagged",
                "order_ref": order.ref,
                "reconciliation_id": item.id,
                "messages_recorded": 0,
            }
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
    payload_hash: str | None = None,
    repeat_result: str = RESULT_ALREADY_PROCESSED,
    on_conflict: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Run `apply` once per event ID. Shared by the webhooks (warehouse, onboarding).

    `apply` writes its effects without committing. The claim row and those effects commit together,
    or, if `apply` raises, both roll back so the sender can retry.

    payload_hash is stored on the claim. For a repeat, on_conflict is called when the stored hash differs;
    it must commit what it records and raise. Without on_conflict, a repeat is answered and not checked.
    """
    claim: WebhookEvent | None = None
    if event_id:
        if session.scalar(select(WebhookEvent.id).where(WebhookEvent.event_id == event_id)) is not None:
            return _answer_repeat(
                session, event_id, payload_hash=payload_hash, repeat_result=repeat_result, on_conflict=on_conflict
            )
        claim = WebhookEvent(
            event_id=event_id,
            event_type=event_type,
            result="",
            received_at=now,
            payload_hash=payload_hash,
        )
        session.add(claim)
        try:
            session.flush()  # the unique event_id catches a concurrent repeat of the same event
        except IntegrityError:
            session.rollback()
            return _answer_repeat(
                session, event_id, payload_hash=payload_hash, repeat_result=repeat_result, on_conflict=on_conflict
            )

    try:
        response = apply()
    except Exception:
        session.rollback()  # nothing of a failed event is kept, including its claim
        raise

    if claim is not None:
        claim.result = response["result"]
    session.commit()
    return response


def _refuse_conflict(session: Session, body: WarehouseEventBody, now: datetime) -> None:
    item = reconciliation.open_event_conflict(session, body, now=now)
    session.commit()
    raise ApiError(
        409,
        {
            "result": "conflict",
            "event_id": body.event_id,
            "reconciliation_id": item.id,
            "message": f"Event {body.event_id} was already received with different details. It was not applied; "
                       f"reconciliation item #{item.id} was opened for the People team and the warehouse.",
        },
    )


def handle_warehouse_event(session: Session, body: WarehouseEventBody, *, now: datetime) -> dict[str, Any]:
    """Apply one warehouse event once. Returns the response body; raises ApiError when the event fails or conflicts."""
    return process_once(
        session,
        event_id=body.event_id,
        event_type=body.type,
        now=now,
        apply=lambda: _apply(session, body, now),
        payload_hash=payload_fingerprint(body),
        repeat_result=RESULT_DUPLICATE,
        on_conflict=lambda: _refuse_conflict(session, body, now),
    )
