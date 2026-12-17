"""Customer gifting: three bundles, and a custom request that goes to the People team.

The bundle contents are "to be confirmed" on the design (v4, screen 6), so they are
empty here on purpose. Nothing is invented for them.
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy.orm import Session

from app.constants import CHANNEL_PEOPLE_TEAM
from app.models import GiftingRequest, User
from app.services import outbox

BUNDLES: list[dict[str, object]] = [
    {
        "id": "bundle-one",
        "name": "Bundle One",
        "audience": "For design partners and early-stage customers",
        "contents": [],
        "contents_status": "to confirm",
    },
    {
        "id": "bundle-two",
        "name": "Bundle Two",
        "audience": "For enterprise accounts and their IT and security teams",
        "contents": [],
        "contents_status": "to confirm",
    },
    {
        "id": "bundle-three",
        "name": "Bundle Three",
        "audience": "For launches, events and partner dinners",
        "contents": [],
        "contents_status": "to confirm",
    },
]


def create_request(
    session: Session,
    *,
    user: User,
    bundle: str | None,
    details: str,
    contact: str,
    needed_by: date | None,
    now: datetime,
) -> GiftingRequest:
    request = GiftingRequest(
        user_id=user.id,
        bundle=bundle,
        details=details,
        contact=contact,
        needed_by=needed_by,
        created_at=now,
    )
    session.add(request)
    session.flush()
    outbox.enqueue(
        session,
        channel=CHANNEL_PEOPLE_TEAM,
        kind="gifting_request",
        recipient="people-team-queue",
        subject=f"Customer gifting request #{request.id}",
        body=(
            f"From: {user.email}\nBundle: {bundle or 'custom request'}\n"
            f"Needed by: {needed_by.isoformat() if needed_by else 'not given'}\n"
            f"Contact: {contact}\n\n{details}"
        ),
        dedupe_key=f"gifting_request:{request.id}",
    )
    session.commit()
    return request
