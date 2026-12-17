"""Office rule: only People team users may order to an office address."""

from __future__ import annotations

from app.constants import ORDER_REJECTED
from app.models import Order
from tests.support import HOME_RECIPIENT, MANAGER, MEMBER, OFFICE_RECIPIENT, PEOPLE, H, make_cart, order_body


def test_member_to_office_is_rejected_with_reason_and_purpose_question(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id, OFFICE_RECIPIENT), headers=H(MEMBER))

    assert response.status_code == 422
    body = response.json()
    assert body["status"] == "rejected"
    assert "Only the People team" in body["reason"]
    assert body["purpose_question"]

    stored = db.query(Order).filter(Order.ref == body["order_ref"]).one()
    assert stored.status == ORDER_REJECTED
    assert stored.to_office is True


def test_office_address_is_caught_even_when_location_is_home(client):
    recipient = dict(HOME_RECIPIENT, address="100 placeholder OFFICE way,  San Francisco CA 94105")
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id, recipient), headers=H(MEMBER))
    assert response.status_code == 422
    assert "Only the People team" in response.json()["reason"]


def test_manager_cannot_send_to_office(client):
    cart_id = make_cart(client, MANAGER, [("CG-TEE-BLK-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id, OFFICE_RECIPIENT), headers=H(MANAGER))
    assert response.status_code == 422


def test_people_team_can_send_to_office(client):
    cart_id = make_cart(client, PEOPLE, [("CG-TEE-BLK-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id, OFFICE_RECIPIENT), headers=H(PEOPLE))
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "placed"
    assert body["to_office"] is True


def test_member_can_send_to_home(client):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201
    assert response.json()["to_office"] is False
