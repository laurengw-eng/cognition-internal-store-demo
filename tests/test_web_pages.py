"""The clickable demo pages in web/: each page loads, and each page's main API call returns what the page shows.

The pages are plain HTML and call /api with the X-User-Email header. These tests check the server side of each page.
"""

from __future__ import annotations

import pytest

from tests.support import HOME_RECIPIENT, MANAGER, MEMBER, PEOPLE, H, make_cart, order_body

PAGES = [
    "index.html",
    "conference.html",
    "conference-help.html",
    "recruiting.html",
    "marketing.html",
    "general.html",
    "accessories.html",
    "gifting.html",
    "product.html",
    "orders.html",
    "order-history.html",
    "cart.html",
    "details.html",
    "recipient.html",
    "date.html",
    "placed.html",
    "order.html",
    "help.html",
    "admin.html",
    "signin.html",
    "approve.html",
]


def _hoodie_id(client) -> int:
    products = client.get("/api/products", headers=H(MEMBER)).json()
    return next(p["id"] for p in products if p["name"] == "Hoodie")


def test_root_serves_the_home_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert 'data-page="home"' in response.text
    assert response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize("page", PAGES)
def test_each_page_returns_200(client, page):
    response = client.get(f"/{page}")
    assert response.status_code == 200, page
    assert response.headers["content-type"].startswith("text/html"), page


def test_the_logo_and_script_are_served(client):
    assert client.get("/brand-symbol.svg").status_code == 200
    assert client.get("/app.js").status_code == 200
    assert client.get("/style.css").status_code == 200


def test_api_routes_are_not_shadowed_by_the_pages(client):
    assert client.get("/api/products").status_code == 401
    assert client.get("/api/products", headers=H(MEMBER)).status_code == 200
    assert client.get("/healthz").json() == {"status": "ok"}


def test_home_calls_products(client):
    products = client.get("/api/products", headers=H(MEMBER)).json()
    assert sorted(p["name"] for p in products) == sorted(
        [
            "Devin otter plush",
            "Hoodie",
            "Crew neck",
            "T-shirt",
            "Denim hat",
            "Drink bottle",
            "Puffer vest",
            "Puffer jacket",
            "Tote bag",
            "Backpack",
        ]
    )


def test_home_order_again_calls_orders(client):
    make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    assert client.get("/api/orders", headers=H(MEMBER)).status_code == 200


def test_collection_page_calls_products_by_collection(client):
    items = client.get("/api/products", params={"collection": "conference"}, headers=H(MEMBER)).json()
    assert "Hoodie" in {p["name"] for p in items}
    assert "Drink bottle" in {p["name"] for p in items}


def test_gifting_page_calls_bundles(client):
    bundles = client.get("/api/gifting/bundles", headers=H(MEMBER)).json()
    assert len(bundles) == 3
    assert all(b["contents_status"] == "to confirm" for b in bundles)


def test_product_page_shows_in_stock_counts_and_the_out_of_stock_xl(client):
    detail = client.get(f"/api/products/{_hoodie_id(client)}", headers=H(MEMBER)).json()
    by_sku = {v["sku"]: v for v in detail["variants"]}
    assert by_sku["CG-HOOD-GRY-M"]["message"] == "50 in stock"
    xl = by_sku["CG-HOOD-BLK-XL"]
    assert xl["status"] == "out_of_stock" and xl["lead_time_days"] == 21
    assert xl["substitute_sku"] == "CG-CREW-BLK-XL"


def test_orders_page_calls_the_callers_orders(client):
    response = client.get("/api/orders", headers=H(MEMBER))
    assert response.status_code == 200
    assert all(o["recipient"] for o in response.json())


def test_cart_page_reads_and_removes_a_line(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2), ("CG-BTL-STL", 1)])
    read = client.get(f"/api/cart/{cart}", headers=H(MEMBER)).json()
    assert read["item_count"] == 3 and read["can_place"] is True
    kept = [{"sku": "CG-BTL-STL", "quantity": 1}]
    after = client.patch(f"/api/cart/{cart}", json={"lines": kept}, headers=H(MEMBER)).json()
    assert [line["sku"] for line in after["lines"]] == ["CG-BTL-STL"]


def test_details_page_calls_me_for_the_prefilled_sender(client):
    me = client.get("/api/me", headers=H(MEMBER)).json()
    assert me["sender_defaults"] == {
        "name": "Sample Member",
        "email": MEMBER,
        "team": "Marketing",
        "office": "San Francisco",
    }


def test_recipient_page_calls_me_for_the_role_behind_the_office_warning(client):
    assert client.get("/api/me", headers=H(MEMBER)).json()["role"] == "member"
    assert client.get("/api/me", headers=H(PEOPLE)).json()["role"] == "people_team"


def test_date_page_calls_the_delivery_window(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    window = client.get(f"/api/cart/{cart}/window", headers=H(MEMBER)).json()
    assert window["total_business_days"] == window["processing_days"] + window["restock_days"] + window["transit_days"] + window["buffer_days"]
    assert window["earliest_date_needed"]


def test_placed_page_calls_the_order(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    placed = client.post("/api/orders", json=order_body(cart), headers=H(MEMBER))
    assert placed.status_code == 201
    order = client.get(f"/api/orders/{placed.json()['id']}", headers=H(MEMBER)).json()
    assert order["status"] == "placed"
    assert order["ship_by"] and order["cancel_cutoff"] and order["cancel_free_minutes"] == 5


def test_order_page_calls_the_order_and_cancel_inside_the_window(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    order_id = client.post("/api/orders", json=order_body(cart), headers=H(MEMBER)).json()["id"]
    cancelled = client.post(f"/api/orders/{order_id}/cancel", headers=H(MEMBER))
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"


def test_help_page_calls_help_and_escalates_what_the_faq_does_not_match(client):
    answered = client.post("/api/help/messages", json={"message": "Where is my order?"}, headers=H(MEMBER)).json()
    assert answered["escalated"] is False
    escalated = client.post("/api/help/messages", json={"message": "Please pass this to the People team."}, headers=H(MEMBER)).json()
    assert escalated["escalated"] is True


def test_admin_page_calls_kpis_spend_stock_flags_and_batch(client):
    for path in ("/api/admin/kpis", "/api/admin/spend?period=month", "/api/admin/spend?period=year", "/api/admin/stock", "/api/admin/flags?status=pending", "/api/admin/batch?office=San Francisco"):
        assert client.get(path, headers=H(PEOPLE)).status_code == 200, path


def test_admin_page_manager_sees_kpis_and_stock_only(client):
    assert client.get("/api/admin/kpis", headers=H(MANAGER)).status_code == 200
    assert client.get("/api/admin/stock", headers=H(MANAGER)).status_code == 200
    assert client.get("/api/admin/spend", headers=H(MANAGER)).status_code == 403
    assert client.get("/api/admin/batch?office=San Francisco", headers=H(MANAGER)).status_code == 403


def test_signin_page_only_accepts_demo_accounts(client):
    assert client.get("/api/me", headers=H("stranger@example.com")).status_code == 401
    assert client.get("/api/me", headers=H(MANAGER)).status_code == 200


def test_office_order_by_a_member_gets_the_purpose_question(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-S", 1)])
    office = dict(HOME_RECIPIENT, location_type="office", name="Office reception", address="100 Placeholder Office Way, San Francisco, CA 94105", city="San Francisco")
    response = client.post("/api/orders", json=order_body(cart, recipient=office), headers=H(MEMBER))
    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "rejected" and "purpose_question" in body
