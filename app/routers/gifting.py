"""Customer gifting: three bundles, and a custom request that goes to the People team."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import utcnow
from app.deps import current_user, get_session
from app.models import User
from app.schemas import GiftingRequestIn
from app.services.gifting import BUNDLES, create_request

router = APIRouter(tags=["gifting"])


@router.get("/gifting/bundles")
def list_bundles(user: User = Depends(current_user)) -> list[dict]:
    return BUNDLES


@router.post("/gifting/requests", status_code=201)
def post_request(
    body: GiftingRequestIn,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
) -> dict:
    request = create_request(
        session,
        user=user,
        bundle=body.bundle,
        details=body.details,
        contact=body.contact,
        needed_by=body.needed_by,
        now=utcnow(),
    )
    return {"request_id": request.id, "status": "sent_to_people_team"}
