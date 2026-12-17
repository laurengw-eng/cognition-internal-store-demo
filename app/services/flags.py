"""Flags: large orders go to the People team with their context.

Phase one rule (brief; first-principles.md sections 6 and 11): an order above the flag
threshold is created as 'flagged' and sent to the People team queue. The People team
decides whether it is a real flag. Caps are phase two and are not enforced here.

Threshold is counted per PRODUCT (all sizes and colours together), so 60 black and
60 white T-shirts is 120 of one item. DECISIONS.md, to confirm.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.constants import (
    CHANNEL_PEOPLE_TEAM,
    FLAG_APPROVED,
    FLAG_DECLINED,
    FLAG_PENDING,
    ORDER_DECLINED,
    ORDER_FLAGGED,
    ORDER_PLACED,
)
from app.errors import ApiError
from app.models import Flag, Order
from app.services import ledger, outbox
from app.services.stock import release


def breaches_for(quantities_by_product: dict[str, int], threshold: int) -> dict[str, int]:
    """Products whose total quantity is above the threshold, with their totals."""
    return {name: total for name, total in quantities_by_product.items() if total > threshold}


def open_flag(
    session: Session,
    order: Order,
    *,
    breaches: dict[str, int],
    threshold: int,
    placed_by_email: str,
    now: datetime,
) -> Flag:
    missing = [name for name in ("purpose", "headcount") if getattr(order, name) in (None, "")]
    context = {
        "order_ref": order.ref,
        "placed_by": placed_by_email,
        "sender_team": order.sender_team,
        "purpose": order.purpose,
        "date_needed": order.date_needed.isoformat(),
        "location": {
            "address": order.recipient_address,
            "city": order.recipient_city,
            "location_type": order.recipient_location_type,
        },
        "headcount": order.headcount,
        "missing": missing,
    }
    flag = Flag(
        order_id=order.id,
        status=FLAG_PENDING,
        threshold=threshold,
        breaches=breaches,
        context=context,
        created_at=now,
    )
    session.add(flag)
    session.flush()

    summary = ", ".join(f"{name} x {qty}" for name, qty in breaches.items())
    body_lines = [
        f"Order {order.ref} is flagged: {summary} (threshold {threshold}).",
        f"Purpose: {order.purpose or 'not given'}",
        f"Needed by: {order.date_needed.isoformat()}",
        f"Location: {order.recipient_city}, {order.recipient_location_type}, {order.recipient_address}",
        f"Headcount: {order.headcount if order.headcount is not None else 'not given'}",
        f"Placed by: {placed_by_email} ({order.sender_team})",
    ]
    if missing:
        body_lines.append(f"Missing context: {', '.join(missing)}")
    outbox.enqueue(
        session,
        channel=CHANNEL_PEOPLE_TEAM,
        kind="flag",
        recipient="people-team-queue",
        subject=f"Flagged order {order.ref}",
        body="\n".join(body_lines),
        dedupe_key=f"flag:{order.ref}",
        order_id=order.id,
    )
    return flag


def decide(
    session: Session,
    flag: Flag,
    *,
    decider_id: int,
    decision: str,
    note: str | None,
    now: datetime,
) -> Flag:
    """Record the People team's decision. Approve places the order; decline releases its stock.

    STUB: no Slack message is sent to the orderer (brief). A decline does write an email
    to the sender in the outbox, so the outcome is not silent.
    """
    order = flag.order
    if flag.status != FLAG_PENDING or order.status != ORDER_FLAGGED:
        raise ApiError(409, {"message": "This order is no longer waiting for a decision."})
    flag.decided_at = now
    flag.decided_by_id = decider_id
    flag.decision_note = note
    if decision == "approve":
        flag.status = FLAG_APPROVED
        order.status = ORDER_PLACED
        ledger.write_charges(session, order, now=now)  # flagged orders are charged on approval
        from app.services.orders import emit_receipts  # local import: orders imports flags

        emit_receipts(session, order)
    else:
        flag.status = FLAG_DECLINED
        order.status = ORDER_DECLINED
        for line in order.lines:
            release(line.variant, line.quantity)
        outbox.notify_contact(
            session,
            order,
            contact=order.sender_email,
            role="sender",
            kind="order_declined",
            subject=f"Order {order.ref} was not approved",
            body=f"The People team did not approve order {order.ref}. {note or ''}".strip(),
        )
    session.commit()
    return flag
