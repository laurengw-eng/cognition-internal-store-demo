"""Outbox: the place where every outgoing message is recorded.

STUB: nothing is delivered. Email, SMS, the People team queue and the warehouse
all end here as rows in the `outbox` table, and each write is logged. Swapping in
a real sender means reading unsent rows and marking them sent; the rest of the
code does not change.

Messages are de-duplicated by `dedupe_key`, so a repeated webhook or a retried
request records each send once.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import CHANNEL_EMAIL, CHANNEL_SMS
from app.db import utcnow
from app.models import Order, OutboxMessage

log = logging.getLogger("merch.outbox")


def enqueue(
    session: Session,
    *,
    channel: str,
    kind: str,
    recipient: str,
    subject: str,
    body: str,
    dedupe_key: str,
    order_id: int | None = None,
) -> tuple[OutboxMessage, bool]:
    """Record a message. Returns (message, created). created is False when the key was already recorded."""
    existing = session.scalar(select(OutboxMessage).where(OutboxMessage.dedupe_key == dedupe_key))
    if existing is not None:
        return existing, False
    message = OutboxMessage(
        channel=channel,
        kind=kind,
        recipient=recipient,
        subject=subject,
        body=body,
        dedupe_key=dedupe_key,
        order_id=order_id,
        created_at=utcnow(),
    )
    session.add(message)
    session.flush()
    log.info("outbox recorded: channel=%s kind=%s to=%s key=%s", channel, kind, recipient, dedupe_key)
    return message, True


def contact_channel(contact: str) -> str:
    """Email when the contact has an @, otherwise SMS (phone). Phone-only sends are a stub too."""
    return CHANNEL_EMAIL if "@" in contact else CHANNEL_SMS


def notify_contact(
    session: Session,
    order: Order,
    *,
    contact: str,
    role: str,
    kind: str,
    subject: str,
    body: str,
    key_extra: str = "",
) -> tuple[OutboxMessage, bool]:
    """Send a message about an order to one person: role is 'sender' or 'recipient'.

    key_extra separates messages of the same kind that should both go out (for
    example a second tracking number after a correction).
    """
    key = f"{kind}:{order.ref}:{role}" + (f":{key_extra}" if key_extra else "")
    return enqueue(
        session,
        channel=contact_channel(contact),
        kind=kind,
        recipient=contact,
        subject=subject,
        body=body,
        dedupe_key=key,
        order_id=order.id,
    )
