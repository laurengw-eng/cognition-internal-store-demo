"""The ship window (first-principles.md section 24, items 3 and 4, 17 Dec 2026).

The window is processing + restock lead time + transit + buffer, in business days. The restock lead time is ADDED
to transit, not compared with it. The API returns the breakdown wherever the window is shown: the cart, an order,
a too-soon rejection, and a kit's approval.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import select

from app.config import Settings
from app.models import Order
from app.services.shipping import ship_window_breakdown
from app.services.warehouse import StubWarehouseClient
from tests.support import HOME_RECIPIENT, MEMBER, PEOPLE, H, days_from_now, make_cart, onboard, order_body


def _window(restock: int, total: int) -> dict:
    return {
        "processing_days": 1,
        "restock_days": restock,
        "transit_days": 5,
        "buffer_days": 1,
        "total_business_days": total,
    }


def test_the_owners_example_is_ten_business_days():
    # Restock 3, transit 5, processing 1, buffer 1: the restock is added, so the total is 10 (not 7, which max() gave).
    assert ship_window_breakdown(Settings(), 3) == _window(3, 10)


def test_no_restock_is_the_plain_window():
    assert ship_window_breakdown(Settings()) == _window(0, 7)


def test_a_cart_of_items_in_stock_shows_the_window_with_no_restock(client):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    cart = client.get(f"/api/cart/{cart_id}", headers=H(MEMBER)).json()
    assert cart["ship_window"] == _window(0, 7)


def test_a_cart_with_an_out_of_stock_item_shows_its_restock_time_added_to_transit(client):
    # CG-HOOD-GRY-XL is out of stock with a 21-day restock: 1 + 21 + 5 + 1 = 28. It cannot be placed until restocked.
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-GRY-XL", 1)])
    cart = client.get(f"/api/cart/{cart_id}", headers=H(MEMBER)).json()
    assert cart["can_place"] is False
    assert cart["ship_window"] == _window(21, 28)


def test_a_placed_order_carries_its_window(client):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201, response.text
    assert response.json()["ship_window"] == _window(0, 7)


def test_a_too_soon_date_is_refused_with_the_window_and_the_earliest_date(client):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    response = client.post(
        "/api/orders",
        json={"cart_id": cart_id, "recipient": HOME_RECIPIENT, "date_needed": days_from_now(1)},
        headers=H(MEMBER),
    )
    assert response.status_code == 422
    body = response.json()
    assert "too soon" in body["reason"]
    assert body["ship_window"] == _window(0, 7)
    assert date.fromisoformat(body["earliest_date_needed"]) > date.fromisoformat(days_from_now(1))


def test_a_kit_draft_shows_the_window_with_the_warehouse_restock(client, db):
    # Home office London, XL hoodie restocks in 21 days: 1 + 21 + 5 + 1 = 28, back from Mon 11 Jan 2027.
    response = onboard(client, home_office="London", sizes={"t_shirt": "M", "hoodie": "XL"})
    assert response.json()["kit"]["ship_by"] == "2026-11-27"
    assert response.json()["kit"]["ship_window"] == _window(21, 28)


def test_a_kit_approval_shows_the_window_it_was_approved_on(client, db):
    # The L hoodie is in stock, but the warehouse reports a 5-day restock for it: 1 + 5 + 5 + 1 = 12, back from Mon 11 Jan 2027.
    client.app.state.warehouse = StubWarehouseClient(lead_times={"CG-HOOD-BLK-L": 5})
    onboard(client, home_office="London")
    (kit,) = db.scalars(select(Order).where(Order.kind == "starter_kit")).all()
    approved = client.post(f"/api/admin/starter-kits/{kit.id}/approve", headers=H(PEOPLE))
    assert approved.status_code == 200, approved.text
    assert approved.json()["ship_by"] == "2026-12-21"
    assert approved.json()["ship_window"] == _window(5, 12)


def test_a_kit_with_no_warehouse_figure_has_no_window_yet(client, db):
    client.app.state.warehouse = StubWarehouseClient(unknown={"CG-HOOD-BLK-L"})
    onboard(client, home_office="London")
    (kit,) = db.scalars(select(Order).where(Order.kind == "starter_kit")).all()
    assert kit.ship_window is None
    assert kit.ship_by is None
