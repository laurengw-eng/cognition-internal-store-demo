"""Recipient pre-fill (web/app.js, the recipient step).

The recipient step reads GET /api/orders, takes the newest order that was placed, and fills the recipient fields
(name, address, city, location type, contact) from that order's recipient. These tests check what the API gives the page.
"""

from __future__ import annotations

from tests.support import HOME_RECIPIENT, MANAGER, MEMBER, OFFICE_RECIPIENT, PEOPLE, H, make_cart, order_body

VENUE_RECIPIENT = {
    "name": "Venue desk",
    "address": "1 Test Plaza, San Francisco, CA 94103",
    "city": "San Francisco",
    "location_type": "event",
    "contact": "venue@example.com",
}

RECIPIENT_FIELDS = ("name", "address", "city", "location_type", "contact")


def _place(client, email: str, recipient: dict, sku: str = "CG-TEE-BLK-M") -> int:
    cart = make_cart(client, email, [(sku, 1)])
    response = client.post("/api/orders", json=order_body(cart, recipient), headers=H(email))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_the_most_recent_order_recipient_is_what_the_order_api_gives_the_page(client):
    _place(client, MEMBER, HOME_RECIPIENT)
    latest_id = _place(client, MEMBER, VENUE_RECIPIENT, "CG-BTL-STL")

    orders = client.get("/api/orders", headers=H(MEMBER))
    assert orders.status_code == 200
    placed = [o for o in orders.json() if o["placed_at"]]
    newest = max(placed, key=lambda o: o["placed_at"])

    assert newest["id"] == latest_id
    # The page pre-fills from these fields; the API returns each one for the order.
    assert newest["recipient"] == {field: VENUE_RECIPIENT[field] for field in RECIPIENT_FIELDS}
    assert newest["placed_at"]


def test_a_person_with_no_orders_gets_nothing_to_pre_fill(client):
    _place(client, MEMBER, HOME_RECIPIENT)

    # MANAGER has placed nothing: the API gives no order, so the page leaves the recipient fields empty.
    assert client.get("/api/orders", headers=H(MANAGER)).json() == []
    assert client.get("/api/orders", headers=H(PEOPLE)).json() == []


def test_a_refused_order_is_never_the_one_the_page_pre_fills_from(client):
    # A member sending to an office is refused (the office rule). The refused order is kept with no placed date,
    # so with only that order on record the page has nothing to pre-fill from.
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    refused = client.post("/api/orders", json=order_body(cart, OFFICE_RECIPIENT), headers=H(MEMBER))
    assert refused.status_code == 422 and refused.json()["status"] == "rejected"

    orders = client.get("/api/orders", headers=H(MEMBER)).json()
    assert [o["status"] for o in orders] == ["rejected"]
    assert orders[0]["placed_at"] is None
