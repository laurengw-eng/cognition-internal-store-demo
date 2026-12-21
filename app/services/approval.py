"""Approval links for flagged orders.

A flag message carries one link: <PUBLIC_BASE_URL>/approve.html?flag=<id>&token=<token>. The link lets the
ordering team's manager (or the People team) approve the order from a browser, without the Slack button.

The token is an HMAC-SHA256 over the flag id, the approver's user id and the expiry time, so it is bound to one
flag and one person, and a change to any part fails. It expires 24 hours after the flag was opened. Approval itself
is in services/flags.py (approve_by_link): it records the approver's name and the time, and only once.

The link carries no address: the flag's recipient address is never in the token, the link, or the approval page.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import ROLE_MANAGER, ROLE_PEOPLE_TEAM
from app.errors import ApiError
from app.models import Flag, User

APPROVAL_TTL = timedelta(hours=24)

INVALID_LINK = "This approval link is not valid. Ask for the flag message again."
EXPIRED_LINK = "This approval link has expired. Links last 24 hours."


def _epoch(moment: datetime) -> int:
    """Whole seconds since 1970. Naive datetimes in this app are UTC (app/db.py utcnow)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_token(flag_id: int, approver_id: int, *, issued_at: datetime, secret: str) -> str:
    """flag.approver.expiry.signature. The signature covers all three, so none can be changed."""
    expires = _epoch(issued_at + APPROVAL_TTL)
    payload = f"{flag_id}.{approver_id}.{expires}"
    return f"{payload}.{_sign(payload, secret)}"


def verify_token(token: str, *, flag_id: int, secret: str, now: datetime) -> int:
    """The approver's user id, if the token is genuine, for this flag, and not expired. Otherwise refused."""
    parts = (token or "").split(".")
    if len(parts) != 4:
        raise ApiError(403, {"message": INVALID_LINK})
    token_flag, approver, expires, signature = parts
    payload = f"{token_flag}.{approver}.{expires}"
    if not hmac.compare_digest(_sign(payload, secret).encode(), signature.encode()):
        raise ApiError(403, {"message": INVALID_LINK})
    if not (token_flag.isdigit() and approver.isdigit() and expires.isdigit()) or int(token_flag) != flag_id:
        raise ApiError(403, {"message": INVALID_LINK})
    if _epoch(now) >= int(expires):
        raise ApiError(403, {"message": EXPIRED_LINK})
    return int(approver)


def approval_link(settings: Settings, flag_id: int, approver_id: int, *, issued_at: datetime) -> str:
    """The one link a message carries: <site base>/approve.html?flag=<id>&token=<token>."""
    token = make_token(flag_id, approver_id, issued_at=issued_at, secret=settings.approval_link_secret)
    base = settings.public_base_url.rstrip("/")
    return f"{base}/approve.html?{urlencode({'flag': flag_id, 'token': token})}"


def may_approve(user: User, flag: Flag) -> bool:
    """The People team, or the manager of the team that placed the order."""
    if user.role == ROLE_PEOPLE_TEAM:
        return True
    return user.role == ROLE_MANAGER and user.team == flag.order.sender_team


def check_link(flag: Flag, *, token: str, user: User, settings: Settings, now: datetime) -> None:
    """Refuses unless the token is genuine, for this flag, unexpired, sent to this signed-in person, and
    that person may approve this order. Returns nothing: the caller goes on only when this passes."""
    approver_id = verify_token(token, flag_id=flag.id, secret=settings.approval_link_secret, now=now)
    if approver_id != user.id:
        raise ApiError(403, {"message": "This link was sent to someone else. Sign in as the person it was sent to."})
    if not may_approve(user, flag):
        raise ApiError(403, {"message": "Only the manager of the ordering team, or the People team, can approve this order."})


def recorded_approval(session: Session, flag: Flag) -> tuple[str | None, datetime | None]:
    """Who decided the flag (approved or declined), and when: for the approval page and the refusal message."""
    decider = session.get(User, flag.decided_by_id) if flag.decided_by_id else None
    return (decider.name if decider else None), flag.decided_at


def approval_view(session: Session, flag: Flag) -> dict:
    """What the approval page shows: the event context and the order's quantity. The recipient's address is never
    included, whoever is signed in. Everything here is also what the flag's context already holds, minus the address."""
    context = flag.context or {}
    location = context.get("location") or {}
    decided_by, decided_at = recorded_approval(session, flag)
    return {
        "flag_id": flag.id,
        "order_ref": flag.order.ref,
        "status": flag.status,
        "event": {
            "purpose": context.get("purpose"),
            "date_needed": context.get("date_needed"),
            "headcount": context.get("headcount"),
            "city": location.get("city"),
            "location_type": location.get("location_type"),
            "ordering_team": context.get("sender_team") or flag.order.sender_team,
        },
        "breaches": flag.breaches,
        "threshold": flag.threshold,
        "order_quantity": sum(line.quantity for line in flag.order.lines),
        "decided_by": decided_by,
        "decided_at": decided_at.isoformat() if decided_at else None,
    }
