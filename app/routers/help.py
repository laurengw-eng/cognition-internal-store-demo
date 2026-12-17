"""Help chat (phase one): gives help from the FAQ and escalates anything else to the People team."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import utcnow
from app.deps import current_user, get_session
from app.models import User
from app.schemas import HelpMessageIn
from app.services.help import handle_message

router = APIRouter(tags=["help"])


@router.post("/help/messages", status_code=201)
def post_message(
    body: HelpMessageIn,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    message = handle_message(session, user=user, text=body.message, now=utcnow())
    return {"message_id": message.id, "reply": message.reply, "escalated": message.escalated}
