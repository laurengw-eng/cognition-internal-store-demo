"""Cancel window: free within 5 minutes of placing; after that, until the cut-off date."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.constants import ORDER_CANCELLED, ORDER_SHIPPED
from app.errors import ApiError
from app.models import Order, User, Variant
from app.services.orders import cancel_order, in_cancel_window
from app.services.tracking import apply_tracking
from tests.support import MANAGER, MEMBER, H, make_cart, order_body


def _place(client, email: str = MEMBER) -> dict:
    cart_id = make_cart(client, email, [("CG-HOOD-GRY-M", 3)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(email))
    assert response.status_code == 201, response.text
    return response.json()


def _row_and_user(db, order: dict) -> tuple[Order, User]:
    row = db.get(Order, order["id"])
    return row, db.get(User, row.placed_by_id)


def test_cancel_inside_five_minutes_releases_stock(client, db):
    order = _place(client)
    response = client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER))
    assert response.status_code == 200
    assert response.json()["status"] == ORDER_CANCELLED
    db.expire_all()
    assert db.query(Variant).filter(Variant.sku == "CG-HOOD-GRY-M").one().reserved == 0


def test_window_rules_as_functions(settings):
    placed = datetime(2026, 12, 17, 9, 0, 0)
    order = Order(placed_at=placed, cancel_cutoff=datetime(2026, 12, 28, 0, 0, 0))
    assert in_cancel_window(order, placed, settings) is True
    assert in_cancel_window(order, placed + timedelta(minutes=5), settings) is True  # boundary: still free
    assert in_cancel_window(order, placed + timedelta(minutes=5, seconds=1), settings) is True  # before cutoff
    assert in_cancel_window(order, datetime(2026, 12, 27, 23, 59, 59), settings) is True
    assert in_cancel_window(order, datetime(2026, 12, 28, 0, 0, 0), settings) is False  # cutoff reached


def test_after_five_minutes_but_before_cutoff_still_cancels(client, db, settings):
    row, user = _row_and_user(db, _place(client))
    later = row.placed_at + timedelta(minutes=6)
    assert later < row.cancel_cutoff
    cancel_order(db, order=row, user=user, settings=settings, now=later)
    assert row.status == ORDER_CANCELLED


def test_cancel_after_cutoff_is_refused(client, db, settings):
    row, user = _row_and_user(db, _place(client))
    late = row.cancel_cutoff + timedelta(minutes=1)
    with pytest.raises(ApiError) as refused:
        cancel_order(db, order=row, user=user, settings=settings, now=late)
    assert refused.value.status_code == 409
    assert "cancel window has closed" in refused.value.body["message"]
    assert row.status != ORDER_CANCELLED


def test_members_cannot_cancel_each_others_orders(client):
    order = _place(client)
    response = client.post(f"/api/orders/{order['id']}/cancel", headers=H(MANAGER))
    assert response.status_code == 403


def test_shipped_orders_cannot_be_cancelled(client, db):
    order = _place(client)
    row, _ = _row_and_user(db, order)
    apply_tracking(db, order=row, tracking_number="TRK-1", carrier="Sample carrier")
    assert row.status == ORDER_SHIPPED
    response = client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER))
    assert response.status_code == 409
