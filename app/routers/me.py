"""The signed-in user's profile. The order form pre-fills its sender details from here."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.deps import current_user, get_session
from app.models import Employee, User
from app.views import me_out, own_sizes_out

router = APIRouter(tags=["profile"])


@router.get("/me")
def me(user: User = Depends(current_user)) -> dict:
    return me_out(user)


@router.get("/me/sizes")
def my_sizes(user: User = Depends(current_user), session: Session = Depends(get_session)) -> dict:
    """The signed-in person's own merch sizes. Nobody else's: there is no way to ask for another row."""
    employee = session.scalar(select(Employee).where(func.lower(Employee.email) == user.email.lower()))
    return own_sizes_out(employee)
