"""Cart: POST creates one, GET reads it, PATCH replaces its lines. Stock is checked when ordering."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import utcnow
from app.deps import current_user, get_session, get_settings
from app.errors import ApiError
from app.models import Cart, User
from app.schemas import CartIn
from app.services.business_days import countries_for, is_supported_country
from app.services.orders import create_cart, replace_cart_lines
from app.services.shipping import earliest_date_needed, ship_by_for, ship_window_days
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


@router.get("/cart/{cart_id}/window")
def delivery_window(
    cart_id: int,
    country: str | None = Query(default=None, min_length=2, max_length=2, description="Recipient's ISO country code. Blank means the origin."),
    date_needed: date | None = Query(default=None, description="When given, the ship-by date is worked out for it."),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict:
    """The delivery window for this cart, in business days, with each part. Read-only; the same rules place_order uses.

    Window = processing + restock + transit + buffer, where restock is the longest lead time of any line that is
    out of stock. A cart that can be placed has every line in stock, so its restock is 0.
    """
    cart = _own_cart(session, cart_id, user)
    destination = (country or settings.origin_country).upper()
    if not is_supported_country(destination):
        raise ApiError(422, {"message": f"Country {destination!r} has no public holiday calendar."})
    restock = max((line.variant.lead_time_days or 0 for line in cart.lines if line.variant.available <= 0), default=0)
    countries = countries_for(settings.origin_country, destination)
    today = utcnow().date()  # the same 'today' place_order uses
    out: dict = {
        "cart_id": cart.id,
        "destination_country": destination,
        "unit": "business days",
        "processing_days": settings.processing_days,
        "restock_days": restock,
        "transit_days": settings.transit_days,
        "buffer_days": settings.shipping_buffer_days,
        "total_business_days": ship_window_days(settings, restock),
        "earliest_date_needed": earliest_date_needed(today, settings, countries).isoformat(),
        "ship_by": None,
    }
    if date_needed is not None:
        out["ship_by"] = ship_by_for(date_needed, settings, countries).isoformat()
    return out
