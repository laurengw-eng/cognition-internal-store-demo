"""API smoke tests: sign-in, catalogue without prices, the order flow, gifting and help."""

from __future__ import annotations

from sqlalchemy import select

from app.models import OutboxMessage
from tests.support import HOME_RECIPIENT, MEMBER, PEOPLE, H, make_cart, order_body


def test_every_api_call_needs_a_known_user(client):
    assert client.get("/api/products").status_code == 401
    assert client.get("/api/products", headers=H("nobody@example.com")).status_code == 401


def test_catalogue_lists_every_product_and_no_prices_for_members(client):
    products = client.get("/api/products", headers=H(MEMBER)).json()
    # The six design items, then the four the owner added on 20 Dec 2026.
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
    hoodie = next(p for p in products if p["name"] == "Hoodie")
    detail = client.get(f"/api/products/{hoodie['id']}", headers=H(MEMBER)).json()
    assert "unit_cost_cents" not in str(detail)
    assert sorted(v["colour"] for v in detail["variants"] if v["size"] == "M") == ["Black", "Grey"]


def test_home_shop_lines_match_design_v3(client):
    # Home shows each product's first variant as "colour (or size) · SKU without the size" (design v3, 1. Home).
    listed = client.get("/api/products", headers=H(MEMBER)).json()
    lines = {}
    for p in listed:
        detail = client.get(f"/api/products/{p['id']}", headers=H(MEMBER)).json()
        first = detail["variants"][0]
        code = first["sku"].rsplit("-", 1)[0] if detail["size_kind"] == "apparel" else first["sku"]
        lines[p["name"]] = f"{first['colour'] or first['size']} · {code}"
    assert lines == {
        "Devin otter plush": "One size · CG-OTTER-01",
        "Hoodie": "Grey · CG-HOOD-GRY",
        "Crew neck": "Black · CG-CREW-BLK",
        "T-shirt": "Black · CG-TEE-BLK",
        "Denim hat": "Washed denim · CG-HAT-DNM",
        "Drink bottle": "Steel · CG-BTL-STL",
        # Added 20 Dec 2026 (owner): not in design v3, so their lines are pinned here as the catalogue has them.
        "Puffer vest": "Black · CG-PVEST-BLK",
        "Puffer jacket": "Black · CG-PJKT-BLK",
        "Tote bag": "Natural · CG-TOTE-NAT",
        "Backpack": "Black · CG-PACK-BLK",
    }


def test_people_team_sees_unit_cost(client):
    products = client.get("/api/products", headers=H(PEOPLE)).json()
    hoodie = next(p for p in products if p["name"] == "Hoodie")
    detail = client.get(f"/api/products/{hoodie['id']}", headers=H(PEOPLE)).json()
    assert all("unit_cost_cents" in v for v in detail["variants"])


def test_collection_filter(client):
    recruiting = client.get("/api/products", params={"collection": "recruiting"}, headers=H(MEMBER)).json()
    assert {p["name"] for p in recruiting} == {
        "Hoodie",
        "Crew neck",
        "T-shirt",
        "Denim hat",
        "Puffer vest",
        "Puffer jacket",
        "Tote bag",
        "Backpack",
    }


def test_profile_gives_sender_defaults(client):
    me = client.get("/api/me", headers=H(MEMBER)).json()
    assert me["sender_defaults"]["email"] == MEMBER
    assert me["sender_defaults"]["team"] == "Marketing"


def test_order_flow_end_to_end_with_editable_sender(client, db):
    cart = client.post(
        "/api/cart",
        json={"lines": [{"sku": "CG-TEE-BLK-M", "quantity": 2}]},
        headers=H(MEMBER),
    ).json()
    assert cart["can_place"] is True and cart["item_count"] == 2

    body = order_body(cart["id"], purpose="Team offsite", headcount=6, sender={"name": "Sample Member (edited)"})
    response = client.post("/api/orders", json=body, headers=H(MEMBER))
    assert response.status_code == 201
    order = response.json()
    assert order["status"] == "placed"
    assert order["sender"]["name"] == "Sample Member (edited)"
    assert order["sender"]["email"] == MEMBER
    assert order["ship_by"] and order["cancel_cutoff"]
    assert "total_cost_cents" not in order  # members do not see cost
    assert order["cancel_free_minutes"] == 5

    receipts = db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "receipt")).all()
    assert {m.recipient for m in receipts} == {MEMBER, HOME_RECIPIENT["contact"]}

    cart_after = client.get(f"/api/cart/{cart['id']}", headers=H(MEMBER))
    assert cart_after.status_code == 404  # placed carts are used up


def test_people_team_sees_order_cost(client):
    cart_id = make_cart(client, PEOPLE, [("CG-TEE-BLK-M", 2)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(PEOPLE)).json()
    assert order["total_cost_cents"] == 2 * 1100


def test_date_too_soon_is_refused(client):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    from datetime import timedelta

    from app.db import utcnow

    too_soon = (utcnow() + timedelta(days=1)).date().isoformat()
    response = client.post("/api/orders", json=order_body(cart_id, date_needed=too_soon), headers=H(MEMBER))
    assert response.status_code == 422
    assert "too soon" in response.json()["reason"]


def test_members_only_see_their_own_orders(client):
    cart_id = make_cart(client, PEOPLE, [("CG-TEE-BLK-M", 1)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(PEOPLE)).json()
    assert client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).status_code == 403
    assert client.get("/api/orders", headers=H(MEMBER)).json() == []
    assert len(client.get("/api/orders", params={"all": True}, headers=H(PEOPLE)).json()) == 1


def test_cart_lines_can_be_replaced_and_unknown_skus_refused(client):
    cart = client.post("/api/cart", json={"lines": [{"sku": "CG-TEE-BLK-M", "quantity": 2}]}, headers=H(MEMBER)).json()
    updated = client.patch(
        f"/api/cart/{cart['id']}",
        json={"lines": [{"sku": "CG-TEE-WHT-L", "quantity": 3}]},
        headers=H(MEMBER),
    ).json()
    assert [line["sku"] for line in updated["lines"]] == ["CG-TEE-WHT-L"]
    assert updated["item_count"] == 3

    bad = client.post("/api/cart", json={"lines": [{"sku": "NOPE-1", "quantity": 1}]}, headers=H(MEMBER))
    assert bad.status_code == 422


def test_help_answers_faq_and_escalates_the_rest(client, db):
    answered = client.post("/api/help/messages", json={"message": "How do I cancel an order?"}, headers=H(MEMBER)).json()
    assert answered["escalated"] is False
    assert "5 minutes" in answered["reply"]

    escalated = client.post("/api/help/messages", json={"message": "I ordered the wrong quantity."}, headers=H(MEMBER)).json()
    assert escalated["escalated"] is True
    assert db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "help_escalation")).one()


def test_gifting_bundles_and_custom_request_goes_to_people_team(client, db):
    bundles = client.get("/api/gifting/bundles", headers=H(MEMBER)).json()
    assert [b["name"] for b in bundles] == ["Bundle One", "Bundle Two", "Bundle Three"]
    assert all(b["contents"] == [] and b["contents_status"] == "to confirm" for b in bundles)

    response = client.post(
        "/api/gifting/requests",
        json={"details": "Twenty welcome kits for a design partner", "contact": "partner@example.com"},
        headers=H(MEMBER),
    )
    assert response.status_code == 201
    assert db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "gifting_request")).one()
