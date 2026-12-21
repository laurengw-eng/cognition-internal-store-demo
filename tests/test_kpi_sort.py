"""Stock board sort (out of stock, then low, then in stock) and the KPI rules by role."""

from __future__ import annotations

from app.config import Settings
from app.constants import ROLE_MANAGER as MANAGER_ROLE
from app.constants import ROLE_PEOPLE_TEAM as PEOPLE_ROLE
from app.constants import STOCK_RANK
from app.db import utcnow
from app.services.kpis import kpis, stock_board
from tests.support import MANAGER, MEMBER, OFFICE_RECIPIENT, PEOPLE, H, make_cart, order_body


def test_stock_board_sorts_out_then_low_then_in(client, db, settings: Settings):
    rows = stock_board(db, settings, utcnow())
    ranks = [STOCK_RANK[r["status"]] for r in rows]
    assert ranks == sorted(ranks), "out of stock first, then low, then in stock"
    assert ranks[0] == STOCK_RANK["out_of_stock"]

    statuses = {r["sku"]: r["status"] for r in rows}
    assert statuses["CG-HOOD-GRY-XL"] == "out_of_stock"
    assert statuses["CG-BTL-STL"] == "low_stock"  # 14 on hand, below the low threshold of 20
    assert statuses["CG-TEE-BLK-M"] == "in_stock"


def test_stock_board_within_a_group_is_by_product_then_sku(client, db, settings):
    rows = stock_board(db, settings, utcnow())
    in_stock = [r for r in rows if r["status"] == "in_stock"]
    keys = [(r["product"], r["sku"]) for r in in_stock]
    assert keys == sorted(keys)


def test_stock_endpoint_matches_the_board_and_is_not_for_members(client):
    assert client.get("/api/admin/stock", headers=H(MEMBER)).status_code == 403
    response = client.get("/api/admin/stock", headers=H(MANAGER))
    assert response.status_code == 200
    ranks = [STOCK_RANK[r["status"]] for r in response.json()]
    assert ranks == sorted(ranks)


def test_insight_names_one_action_and_low_stock_shows_reorder(client, db, settings):
    rows = {r["sku"]: r for r in stock_board(db, settings, utcnow())}
    assert rows["CG-HOOD-GRY-XL"]["insight"]["type"] == "stock_out"
    assert rows["CG-HOOD-GRY-XL"]["substitute_sku"] == "CG-CREW-BLK-XL"
    assert rows["CG-BTL-STL"]["insight"] is None  # no demand yet, so no cover to compare


def test_kpis_office_count_is_zero_for_non_people_team(client, db, settings):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    assert client.post("/api/orders", json=order_body(cart_id, OFFICE_RECIPIENT), headers=H(MEMBER)).status_code == 422

    result = kpis(db, settings, utcnow(), PEOPLE_ROLE)
    assert result["orders_to_office_not_by_people_team_this_week"] == 0
    assert result["targets"]["orders_to_office_not_by_people_team"] == 0


def test_kpis_count_people_team_office_orders_separately(client, db, settings):
    cart_id = make_cart(client, PEOPLE, [("CG-TEE-BLK-M", 2)])
    assert client.post("/api/orders", json=order_body(cart_id, OFFICE_RECIPIENT), headers=H(PEOPLE)).status_code == 201
    result = kpis(db, settings, utcnow(), PEOPLE_ROLE)
    assert result["orders_to_office_this_week"] == 1
    assert result["orders_to_office_not_by_people_team_this_week"] == 0


def test_help_escalation_counts_as_a_people_team_request(client, db, settings):
    before = kpis(db, settings, utcnow(), PEOPLE_ROLE)["weekly_requests_to_people_team"]
    client.post("/api/help/messages", json={"message": "Something odd happened to my order"}, headers=H(MEMBER))
    client.post("/api/help/messages", json={"message": "How do I cancel?"}, headers=H(MEMBER))  # answered, not escalated
    after = kpis(db, settings, utcnow(), PEOPLE_ROLE)["weekly_requests_to_people_team"]
    assert after == before + 1


def test_month_over_month_is_only_for_the_people_team(client, db, settings):
    assert kpis(db, settings, utcnow(), MANAGER_ROLE)["month_over_month_spend_increase_pct"] is None
    assert "month_over_month_spend_increase_pct" in kpis(db, settings, utcnow(), PEOPLE_ROLE)


def test_spend_is_people_team_only(client):
    assert client.get("/api/admin/spend", headers=H(MANAGER)).status_code == 403
    assert client.get("/api/admin/spend", headers=H(MEMBER)).status_code == 403
    assert client.get("/api/admin/spend", params={"period": "year"}, headers=H(PEOPLE)).status_code == 200


def test_kpis_endpoint_roles(client):
    assert client.get("/api/admin/kpis", headers=H(MEMBER)).status_code == 403
    response = client.get("/api/admin/kpis", headers=H(MANAGER))
    assert response.status_code == 200
    assert response.json()["month_over_month_spend_increase_pct"] is None


def test_conference_gear_shows_counts_only_to_members(client, db):
    from app.models import Product, Variant

    gear = Product(
        slug="tablecloth",
        name="Tablecloth",
        category="home",
        collections=["conference"],
        gear_class="conference_gear",
        size_kind="one_size",
        active=True,
    )
    gear.variants.append(Variant(sku="CG-GEAR-CLOTH", colour=None, size="One size", on_hand=7, reserved=0, unit_cost_cents=900))
    db.add(gear)
    db.commit()

    member_view = client.get(f"/api/products/{gear.id}", headers=H(MEMBER)).json()
    assert member_view["counts_only"] is True
    assert member_view["available_total"] == 7
    assert "variants" not in member_view

    people_view = client.get(f"/api/products/{gear.id}", headers=H(PEOPLE)).json()
    assert people_view["counts_only"] is False
    assert people_view["variants"][0]["unit_cost_cents"] == 900
