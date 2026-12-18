"""The delivery window the checkout's date step shows: its parts, and that it agrees with what placing an order enforces."""

from __future__ import annotations

from datetime import date, timedelta

from tests.support import MEMBER, PEOPLE, H, make_cart, order_body


def test_window_shows_each_part_in_business_days(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    window = client.get(f"/api/cart/{cart}/window", headers=H(MEMBER)).json()
    assert window["unit"] == "business days"
    assert window["processing_days"] == 1
    assert window["restock_days"] == 0  # every line is in stock, so nothing is waiting on a restock
    assert window["transit_days"] == 5
    assert window["buffer_days"] == 1
    assert window["total_business_days"] == 7
    assert window["ship_by"] is None


def test_window_works_out_ship_by_for_a_date_needed(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    needed = (date.today() + timedelta(days=30)).isoformat()
    window = client.get(f"/api/cart/{cart}/window", params={"date_needed": needed}, headers=H(MEMBER)).json()
    assert window["ship_by"] is not None
    assert window["ship_by"] < needed


def test_earliest_date_is_the_one_placing_an_order_enforces(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    earliest = client.get(f"/api/cart/{cart}/window", headers=H(MEMBER)).json()["earliest_date_needed"]
    too_soon = date.fromisoformat(earliest) - timedelta(days=1)
    body = order_body(cart, date_needed=too_soon.isoformat())
    rejected = client.post("/api/orders", json=body, headers=H(MEMBER))
    assert rejected.status_code == 422
    assert earliest in rejected.json()["reason"]
    body["date_needed"] = earliest
    placed = client.post("/api/orders", json=body, headers=H(MEMBER))
    assert placed.status_code == 201


def test_a_destination_country_is_taken_into_account(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    home = client.get(f"/api/cart/{cart}/window", headers=H(MEMBER)).json()
    abroad = client.get(f"/api/cart/{cart}/window", params={"country": "KR"}, headers=H(MEMBER)).json()
    assert abroad["destination_country"] == "KR"
    assert abroad["total_business_days"] == home["total_business_days"]
    assert abroad["earliest_date_needed"] >= home["earliest_date_needed"]


def test_an_unknown_country_is_refused(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    response = client.get(f"/api/cart/{cart}/window", params={"country": "ZZ"}, headers=H(MEMBER))
    assert response.status_code == 422


def test_only_the_owner_can_read_a_cart_window(client):
    cart = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    response = client.get(f"/api/cart/{cart}/window", headers=H(PEOPLE))
    assert response.status_code == 403
