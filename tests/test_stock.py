"""Stock limit: anything in stock can be ordered; more than is held is refused with 'N in stock'."""

from __future__ import annotations

from app.models import Variant
from tests.support import MEMBER, make_cart, order_body, H


def _available(db, sku: str) -> int:
    return db.query(Variant).filter(Variant.sku == sku).one().available


def test_quantity_above_stock_is_refused_with_in_stock_message(client):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-GRY-M", 51)])  # 50 on hand

    cart = client.get(f"/api/cart/{cart_id}", headers=H(MEMBER)).json()
    assert cart["lines"][0]["warning"] == "50 in stock"
    assert cart["can_place"] is False

    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "rejected"
    assert body["message"] == "50 in stock"
    assert "CG-HOOD-GRY-M" in body["reason"]


def test_quantity_equal_to_stock_is_placed(client):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-GRY-M", 50)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201
    assert response.json()["status"] == "placed"


def test_out_of_stock_size_is_refused(client):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-GRY-XL", 1)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 422
    assert response.json()["message"] == "0 in stock"


def test_repeated_sku_lines_are_counted_together(client):
    # Two lines of the same SKU: 30 + 30 is 60, more than the 50 held.
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-GRY-M", 30), ("CG-HOOD-GRY-M", 30)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 422
    assert response.json()["message"] == "50 in stock"


def test_placing_reserves_stock_and_a_rejection_reserves_nothing(client, db):
    ok_cart = make_cart(client, MEMBER, [("CG-HOOD-GRY-M", 20)])
    assert client.post("/api/orders", json=order_body(ok_cart), headers=H(MEMBER)).status_code == 201
    assert _available(db, "CG-HOOD-GRY-M") == 30

    bad_cart = make_cart(client, MEMBER, [("CG-HOOD-GRY-M", 40)])
    assert client.post("/api/orders", json=order_body(bad_cart), headers=H(MEMBER)).status_code == 422
    assert _available(db, "CG-HOOD-GRY-M") == 30


def test_out_of_stock_items_show_lead_time_and_substitute(client):
    product_id = client.get("/api/products", headers=H(MEMBER)).json()
    hoodie = next(p for p in product_id if p["name"] == "Hoodie")
    detail = client.get(f"/api/products/{hoodie['id']}", headers=H(MEMBER)).json()
    xl = next(v for v in detail["variants"] if v["sku"] == "CG-HOOD-GRY-XL")
    assert xl["status"] == "out_of_stock"
    assert xl["message"] == "0 in stock"
    assert xl["lead_time_days"] == 21
    assert xl["substitute_sku"] == "CG-CREW-BLK-XL"
