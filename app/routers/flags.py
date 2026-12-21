"""Approval links for flagged orders (services/approval.py). Mounted under /api.

  GET  /api/flags/{id}/approval?token=...   what the approval page shows (no recipient address)
  POST /api/flags/{id}/approve-by-link      {"token": "..."}: approve once, as the signed-in person the link was sent to

The signed-in person comes from the X-User-Email header (the demo sign-in, see app/deps.py). The token must be
genuine, for this flag, unexpired, and sent to that person, and the person must be the manager of the ordering
team or the People team. Each check refuses with a message that says what is wrong.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import utcnow
from app.deps import current_user, get_session, get_settings
from app.errors import ApiError
from app.models import Flag, User
from app.schemas import ApprovalLinkIn
from app.services import approval
from app.services import flags as flag_service

router = APIRouter(prefix="/flags", tags=["flag approval links"])


def _flag_or_404(session: Session, flag_id: int) -> Flag:
    flag = session.get(Flag, flag_id)
    if flag is None:
        raise ApiError(404, {"message": "Flag not found."})
    return flag


@router.get("/{flag_id}/approval")
def get_approval(
    flag_id: int,
    token: str = Query(min_length=1, max_length=300),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    flag = _flag_or_404(session, flag_id)
    approval.check_link(flag, token=token, user=user, settings=settings, now=utcnow())
    return approval.approval_view(session, flag)


@router.post("/{flag_id}/approve-by-link")
def post_approve_by_link(
    flag_id: int,
    body: ApprovalLinkIn,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    flag = _flag_or_404(session, flag_id)
    flag = flag_service.approve_by_link(session, flag, user=user, token=body.token, settings=settings, now=utcnow())
    return approval.approval_view(session, flag)
