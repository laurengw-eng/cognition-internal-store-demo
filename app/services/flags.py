"""Flags: large orders go to the People team with their context.

Phase one rule (brief; first-principles.md sections 6 and 11): an order above the flag
threshold is created as 'flagged' and sent to the People team queue. The People team
decides whether it is a real flag. Caps are phase two and are not enforced here.

Threshold is counted per PRODUCT (all sizes and colours together), so 60 black and
60 white T-shirts is 120 of one item. DECISIONS.md, to confirm.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import (
    CHANNEL_EMAIL,
    CHANNEL_PEOPLE_TEAM,
    FLAG_APPROVED,
    FLAG_DECLINED,
    FLAG_PENDING,
    ORDER_DECLINED,
    ORDER_FLAGGED,
    ORDER_PLACED,
    ROLE_MANAGER,
    ROLE_PEOPLE_TEAM,
)
from app.errors import ApiError
from app.models import Flag, Order, User
from app.services import approval, ledger, outbox
from app.services.stock import release

APPROVE_LINE = "Approve this order (one approval; the link lasts 24 hours)"


@dataclass(frozen=True)
class ApprovalLinks:
    """What a flag message needs to carry an approval link: the flag, the settings for the link, and when it was opened."""

    flag: Flag
    settings: Settings
    issued_at: datetime


def _people_team_approver(session: Session) -> User | None:
    return session.scalar(select(User).where(User.role == ROLE_PEOPLE_TEAM).order_by(User.id).limit(1))


def _with_approval_link(body: str, links: ApprovalLinks | None, approver: User | None) -> str:
    """The message body with its one approval link for this approver. Messages that are not for approving get none."""
    if links is None or approver is None:
        return body
    link = approval.approval_link(links.settings, links.flag.id, approver.id, issued_at=links.issued_at)
    return f"{body}\n{APPROVE_LINE}: {link}"


def notify_team_manager(
    session: Session,
    order: Order,
    *,
    kind: str,
    subject: str,
    body: str,
    links: ApprovalLinks | None = None,
) -> None:
    """Send to the manager of the ordering team. The person who ordered is never contacted about a flag.

    Owner's answer 8 (17 Dec 2026): a flag names the ordering team; the People team asks that team's manager
    to follow up. If the team has no manager on record, the People team queue gets the message instead.
    With `links`, the message carries one approval link for whoever receives it (the manager, or the People team).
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
            body=_with_approval_link(
                f"{body}\nNo manager is recorded for {order.sender_team}, so the People team follows up.",
                links,
                _people_team_approver(session),
            ),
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
        body=_with_approval_link(body, links, manager),
        dedupe_key=f"{kind}:{order.ref}:manager",
        order_id=order.id,
    )


def breaches_for(quantities_by_product: dict[str, int], threshold: int) -> dict[str, int]:
    """Products whose total quantity is above the threshold, with their totals."""
    return {name: total for name, total in quantities_by_product.items() if total > threshold}


def open_flag(
    session: Session,
    order: Order,
    *,
    breaches: dict[str, int],
    threshold: int,
    now: datetime,
    settings: Settings,
) -> Flag:
    missing = [name for name in ("purpose", "headcount") if getattr(order, name) in (None, "")]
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
    session.flush()  # the flag has its id now, which its approval links need
    links = ApprovalLinks(flag=flag, settings=settings, issued_at=now)

    summary = ", ".join(f"{name} x {qty}" for name, qty in breaches.items())
    body_lines = [
        f"Order {order.ref} is flagged: {summary} (threshold {threshold}).",
        f"Purpose: {order.purpose or 'not given'}",
        f"Needed by: {order.date_needed.isoformat()}",
        f"Location: {order.recipient_city}, {order.recipient_location_type} (address held by the People team)",
        f"Headcount: {order.headcount if order.headcount is not None else 'not given'}",
        f"Ordering team: {order.sender_team}",
    ]
    if missing:
        body_lines.append(f"Missing context: {', '.join(missing)}")
    body_lines.append(f"The People team asks the manager of {order.sender_team} to follow up. The person who ordered is not contacted directly.")
    body = "\n".join(body_lines)
    outbox.enqueue(
        session,
        channel=CHANNEL_PEOPLE_TEAM,
        kind="flag",
        recipient="people-team-queue",
        subject=f"Flagged order {order.ref}",
        body=_with_approval_link(body, links, _people_team_approver(session)),
        dedupe_key=f"flag:{order.ref}",
        order_id=order.id,
    )
    notify_team_manager(
        session,
        order,
        kind="flag_follow_up",
        subject=f"Flagged order {order.ref} from {order.sender_team}: please follow up",
        body=body,
        links=links,
    )
    return flag


def approve_by_link(
    session: Session,
    flag: Flag,
    *,
    user: User,
    token: str,
    settings: Settings,
    now: datetime,
) -> Flag:
    """Approve from the approval link in the flag message. Refused unless the token and the person are right (see
    services/approval.py). Once only: a flag that is no longer pending is refused with who decided it and when.
    Approval goes through decide(), so the order is placed, charged and receipted as the People team's approval is."""
    approval.check_link(flag, token=token, user=user, settings=settings, now=now)
    if flag.status == FLAG_APPROVED:
        decider, when = approval.recorded_approval(session, flag)
        stamp = when.strftime("%d %b %Y, %H:%M UTC") if when else "earlier"
        raise ApiError(409, {"message": f"This order was already approved by {decider or 'someone'} on {stamp}."})
    if flag.status == FLAG_DECLINED:
        raise ApiError(409, {"message": "This order was already declined, so it cannot be approved."})
    return decide(session, flag, decider_id=user.id, decision="approve", note=None, now=now)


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
        notify_team_manager(
            session,
            order,
            kind="flag_declined",
            subject=f"Flagged order {order.ref} from {order.sender_team} was not approved",
            body=f"The People team did not approve order {order.ref}. {note or ''}".strip()
            + " Please follow up with the team. The person who ordered is not contacted directly.",
        )
    session.commit()
    return flag
