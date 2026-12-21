"""Flags: large orders are recorded for visibility only.

Owner's decision (21 Dec 2026): an order above the flag threshold goes through like any other order. Nobody
approves it. The flag records the breach, and the People team queue and the ordering team's manager are told,
for visibility, with the event context. Nothing is asked of them.

Threshold is counted per PRODUCT (all sizes and colours together), so 60 black and 60 white T-shirts is 120 of
one item. DECISIONS.md, to confirm.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import CHANNEL_EMAIL, CHANNEL_PEOPLE_TEAM, FLAG_VISIBILITY, ROLE_MANAGER
from app.models import Flag, Order, User
from app.services import outbox

FLAG_NOTICE = "Large order, flagged for visibility. No approval needed. The order has gone through."


def flag_message(order: Order, *, breaches: dict[str, int], threshold: int) -> str:
    """The text of the flag notice: the People team queue's message, and the text the merch Slack post would carry."""
    missing = [name for name in ("purpose", "headcount") if getattr(order, name) in (None, "")]
    summary = ", ".join(f"{name} x {qty}" for name, qty in breaches.items())
    lines = [
        FLAG_NOTICE,
        f"Order {order.ref}: {summary} (threshold {threshold}).",
        f"Purpose: {order.purpose or 'not given'}",
        f"Needed by: {order.date_needed.isoformat()}",
        f"Location: {order.recipient_city}, {order.recipient_location_type} (the address is on the order view)",
        f"Headcount: {order.headcount if order.headcount is not None else 'not given'}",
        f"Ordering team: {order.sender_team}",
    ]
    if missing:
        lines.append(f"Missing context: {', '.join(missing)}")
    return "\n".join(lines)


def notify_team_manager(session: Session, order: Order, *, kind: str, subject: str, body: str) -> None:
    """Tell the manager of the ordering team, for visibility. The person who ordered is never contacted about a flag.

    If the team has no manager on record, the People team queue gets the message instead.
    """
    manager = session.scalar(
        select(User).where(User.role == ROLE_MANAGER, User.team == order.sender_team).order_by(User.id).limit(1)
    )
    if manager is None:
        outbox.enqueue(
            session,
            channel=CHANNEL_PEOPLE_TEAM,
            kind=f"{kind}_no_manager",
            recipient="people-team-queue",
            subject=f"No manager on record for {order.sender_team}: {subject}",
            body=f"{body}\nNo manager is recorded for {order.sender_team}, so this is for the People team's records.",
            dedupe_key=f"{kind}:{order.ref}:people-team",
            order_id=order.id,
        )
        return
    outbox.enqueue(
        session,
        channel=CHANNEL_EMAIL,
        kind=kind,
        recipient=manager.email,
        subject=subject,
        body=body,
        dedupe_key=f"{kind}:{order.ref}:manager",
        order_id=order.id,
    )


def breaches_for(
    quantities_by_product: dict[str, int],
    threshold: int,
    limits: dict[str, int] | None = None,
) -> dict[str, int]:
    """Products whose total quantity is over their limit, with their totals.

    A product's own limit (from limits) is used when it has one; otherwise the flat threshold applies.
    """
    limits = limits or {}
    return {
        name: total
        for name, total in quantities_by_product.items()
        if total > limits.get(name, threshold)
    }


def open_flag(
    session: Session,
    order: Order,
    *,
    breaches: dict[str, int],
    threshold: int,
    now: datetime,
) -> Flag:
    """Record the flag and send its notices. The order itself is placed by the caller, as any other order is."""
    missing = [name for name in ("purpose", "headcount") if getattr(order, name) in (None, "")]
    body = flag_message(order, breaches=breaches, threshold=threshold)
    context = {
        "order_ref": order.ref,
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
        # The notice text, kept with the flag so the Team and Admin pages show exactly what was sent.
        "message": body,
    }
    flag = Flag(
        order_id=order.id,
        status=FLAG_VISIBILITY,
        threshold=threshold,
        breaches=breaches,
        context=context,
        created_at=now,
    )
    session.add(flag)

    outbox.enqueue(
        session,
        channel=CHANNEL_PEOPLE_TEAM,
        kind="flag",
        recipient="people-team-queue",
        subject=f"Flagged order {order.ref} (for visibility)",
        body=body,
        dedupe_key=f"flag:{order.ref}",
        order_id=order.id,
    )
    notify_team_manager(
        session,
        order,
        kind="flag_follow_up",
        subject=f"Flagged order {order.ref} from {order.sender_team} (for visibility)",
        body=body,
    )
    return flag
