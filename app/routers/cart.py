"""Cart: POST creates one, GET reads it, PATCH replaces its lines. Stock is checked when ordering."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import Settings
from app.deps import current_user, get_session, get_settings
from app.errors import ApiError
from app.models import Cart, User
from app.schemas import CartIn
from app.services.orders import create_cart, replace_cart_lines
from app.views import cart_out

router = APIRouter(tags=["cart"])


def _own_cart(session: Session, cart_id: int, user: User) -> Cart:
    cart = session.get(Cart, cart_id)
    if cart is None:
        raise ApiError(404, {"message": "Cart not found."})
    if cart.user_id != user.id:
        raise ApiError(403, {"message": "That cart belongs to someone else."})
    return cart


@router.post("/cart", status_code=201)
def create(
    body: CartIn,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    cart = create_cart(session, user, [line.model_dump() for line in body.lines])
    return cart_out(cart, settings)


@router.get("/cart/{cart_id}")
def read(
    cart_id: int,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    return cart_out(_own_cart(session, cart_id, user), settings)


@router.patch("/cart/{cart_id}")
def replace(
    cart_id: int,
    body: CartIn,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    cart = _own_cart(session, cart_id, user)
    cart = replace_cart_lines(session, cart, user, [line.model_dump() for line in body.lines])
    return cart_out(cart, settings)
