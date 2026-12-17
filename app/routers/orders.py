"""Orders: placement, listing, reading and cancellation. Rules live in app/services/orders.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import ROLE_PEOPLE_TEAM
from app.deps import current_user, get_session, get_settings
from app.errors import ApiError
from app.models import Cart, Order, User
from app.schemas import OrderIn
from app.services.orders import cancel_order, place_order, sender_defaults
from app.views import order_out

router = APIRouter(tags=["orders"])


def _can_see(order: Order, user: User) -> bool:
    return user.role == ROLE_PEOPLE_TEAM or order.placed_by_id == user.id


def _get_order(session: Session, order_id: int, user: User) -> Order:
    order = session.get(Order, order_id)
    if order is None:
        raise ApiError(404, {"message": "Order not found."})
    if not _can_see(order, user):
        raise ApiError(403, {"message": "You can only see your own orders."})
    return order


@router.post("/orders", status_code=201)
def place(
    body: OrderIn,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Place an order. 201 when placed or flagged. 422 with status 'rejected' and a reason otherwise."""
    cart = session.get(Cart, body.cart_id)
    if cart is None:
        raise ApiError(404, {"message": "Cart not found."})
    sender = sender_defaults(user)
    if body.sender is not None:
        sender.update({k: v for k, v in body.sender.model_dump().items() if v is not None})
    order = place_order(
        session,
        user=user,
        cart=cart,
        sender=sender,
        recipient=body.recipient.model_dump(),
        date_needed=body.date_needed,
        purpose=body.purpose,
        headcount=body.headcount,
        settings=settings,
    )
    return order_out(order, user, settings)


@router.get("/orders")
def list_orders(
    everyone: bool = Query(default=False, alias="all", description="People team only: every order, not just yours"),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict]:
    stmt = select(Order).order_by(Order.created_at.desc())
    if not (everyone and user.role == ROLE_PEOPLE_TEAM):
        stmt = stmt.where(Order.placed_by_id == user.id)
    return [order_out(o, user, settings) for o in session.scalars(stmt).all()]


@router.get("/orders/{order_id}")
def read(
    order_id: int,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    return order_out(_get_order(session, order_id, user), user, settings)


@router.post("/orders/{order_id}/cancel")
def cancel(
    order_id: int,
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Free within 5 minutes of placing; after that, until the cut-off date. See DECISIONS.md."""
    order = _get_order(session, order_id, user)
    order = cancel_order(session, order=order, user=user, settings=settings)
    return order_out(order, user, settings)
