"""The signed-in user's profile. The order form pre-fills its sender details from here."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import current_user
from app.models import User
from app.views import me_out

router = APIRouter(tags=["profile"])


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return me_out(user)
