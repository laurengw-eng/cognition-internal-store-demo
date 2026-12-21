"""Order history: the member page (web/order-history.html) and the People team's Admin history (GET /api/admin/orders).

The member page calls GET /api/orders, which returns the signed-in person's own orders, newest first. The Admin
history calls GET /api/admin/orders, which is People team only: a member and a manager are refused.
"""

from __future__ import annotations

from tests.support import MANAGER, MEMBER, PEOPLE, H, make_cart, order_body


def _place(client, email: str, sku: str = "CG-TEE-BLK-M", qty: int = 1) -> int:
    cart = make_cart(client, email, [(sku, qty)])
    response = client.post("/api/orders", json=order_body(cart), headers=H(email))
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_order_history_page_serves(client):
    response = client.get("/order-history.html")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert 'data-page="order-history"' in response.text


def test_order_history_api_returns_the_fields_the_page_shows_for_the_demo_user(client):
    order_id = _place(client, MEMBER, "CG-TEE-BLK-M", 2)
    orders = client.get("/api/orders", headers=H(MEMBER))
    assert orders.status_code == 200
    order = next(o for o in orders.json() if o["id"] == order_id)
    # The columns of the member table: reference, date placed, items and quantities, recipient, delivery window, status.
    assert order["ref"]
    assert order["placed_at"]
    assert order["ship_by"] and order["date_needed"]
    assert order["status"] == "placed"
    assert order["recipient"]["name"]
    line = order["lines"][0]
    assert {"sku", "product", "colour", "size", "quantity"} <= set(line)
    assert line["sku"] == "CG-TEE-BLK-M" and line["quantity"] == 2


def test_order_history_is_newest_first_and_only_the_callers_own(client):
    first = _place(client, MEMBER)
    second = _place(client, MEMBER, "CG-BTL-STL", 1)
    other = _place(client, MANAGER)
    ids = [o["id"] for o in client.get("/api/orders", headers=H(MEMBER)).json()]
    assert ids == [second, first]
    assert other not in ids


def test_order_history_is_empty_for_a_person_with_no_orders(client):
    assert client.get("/api/orders", headers=H(MANAGER)).json() == []


def test_admin_history_refuses_a_member_and_a_manager(client):
    _place(client, MEMBER)
    assert client.get("/api/admin/orders", headers=H(MEMBER)).status_code == 403
    assert client.get("/api/admin/orders", headers=H(MANAGER)).status_code == 403


def test_admin_history_lists_every_order_with_who_placed_it(client):
    member_order = _place(client, MEMBER)
    manager_order = _place(client, MANAGER)
    response = client.get("/api/admin/orders", headers=H(PEOPLE))
    assert response.status_code == 200
    rows = response.json()
    assert [r["id"] for r in rows] == [manager_order, member_order]  # newest first, across the store
    by_id = {r["id"]: r for r in rows}
    placed_by = by_id[member_order]["placed_by"]
    assert placed_by["email"] == MEMBER and placed_by["name"]
    # The same fields the member table reads, plus the placer and the recipient's location type for the venue.
    row = by_id[member_order]
    assert row["recipient"]["location_type"] == "home"
    assert {"ref", "placed_at", "ship_by", "date_needed", "status", "lines", "recipient"} <= set(row)
