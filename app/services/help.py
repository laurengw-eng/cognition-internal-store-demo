"""Help chat, phase one: answers from a short FAQ and escalates everything else.

STUB: no language model is used. A message is matched against keywords. A match gets
the FAQ answer. No match gets an escalation to the People team (an outbox message).
Phase two would let the chat act on the page; phase one does not change any order.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from app.constants import CHANNEL_PEOPLE_TEAM
from app.models import HelpMessage, User
from app.services import outbox

FAQ: list[tuple[tuple[str, ...], str]] = [
    (
        ("cancel",),
        "You can cancel an order for free within 5 minutes of placing it. After that, you can cancel "
        "until the cut-off date shown on the order.",
    ),
    (
        ("track", "tracking", "where is my"),
        "When the warehouse ships an order, the tracking number is emailed to you and to the recipient.",
    ),
    (
        ("stock", "out of stock", "lead time", "in stock"),
        "Stock shows how many the warehouse holds. Out-of-stock items show an estimated lead time and a "
        "suggested substitute.",
    ),
    (
        ("office",),
        "Only the People team can send merch to an office. For an office order, the People team needs "
        "the purpose, the date needed and the headcount.",
    ),
]

ESCALATION_REPLY = (
    "I can't change this from the chat, so I've passed it to the People team. They will reply in this chat."
)


def answer(text: str) -> str | None:
    lowered = text.lower()
    for keywords, reply in FAQ:
        if any(keyword in lowered for keyword in keywords):
            return reply
    return None


def handle_message(session: Session, *, user: User, text: str, now: datetime) -> HelpMessage:
    reply = answer(text)
    escalated = reply is None
    if escalated:
        reply = ESCALATION_REPLY
        outbox.enqueue(
            session,
            channel=CHANNEL_PEOPLE_TEAM,
            kind="help_escalation",
            recipient="people-team-queue",
            subject=f"Help chat escalation from {user.email}",
            body=text,
            dedupe_key=f"help_escalation:{user.id}:{now.isoformat()}",
        )
    message = HelpMessage(user_id=user.id, text=text, reply=reply, escalated=escalated, created_at=now)
    session.add(message)
    session.commit()
    return message
