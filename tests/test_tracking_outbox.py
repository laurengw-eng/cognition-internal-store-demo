"""Tracking emails go to sender and recipient, once per tracking number; every send is recorded."""

from __future__ import annotations

from sqlalchemy import select

from app.constants import ORDER_SHIPPED
from app.models import OutboxMessage, Variant
from tests.support import HOME_RECIPIENT, MEMBER, H, TEST_SECRET, make_cart, order_body

HOOK = "/api/webhooks/warehouse"


def _secret(value: str = TEST_SECRET) -> dict[str, str]:
    return {"X-Warehouse-Secret": value}


def _place(client) -> dict:
    cart_id = make_cart(client, MEMBER, [("CG-TEE-WHT-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201
    return response.json()


def _tracking(order_ref: str, number: str = "1Z-TEST-1") -> dict:
    return {"type": "tracking", "order_ref": order_ref, "tracking_number": number, "carrier": "Sample carrier"}


def _tracking_rows(db) -> list[OutboxMessage]:
    return list(db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "tracking").order_by(OutboxMessage.id)))


def test_webhook_refuses_missing_or_wrong_secret(client):
    body = _tracking("MRC-2001")
    assert client.post(HOOK, json=body).status_code == 401
    assert client.post(HOOK, json=body, headers=_secret("wrong")).status_code == 401


def test_webhook_is_closed_when_no_secret_is_configured(client):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    open_settings = Settings(database_url="sqlite://", warehouse_webhook_secret="")
    unconfigured = create_app("sqlite://", open_settings)
    with TestClient(unconfigured) as other:
        response = other.post(HOOK, json=_tracking("MRC-2001"), headers=_secret(""))
        assert response.status_code == 503


def test_tracking_emails_sender_and_recipient_once_and_records_each(client, db):
    order = _place(client)
    response = client.post(HOOK, json=_tracking(order["ref"]), headers=_secret())
    assert response.status_code == 200
    assert response.json() == {"result": "tracking_recorded", "order_ref": order["ref"], "messages_recorded": 2}

    rows = _tracking_rows(db)
    assert [r.recipient for r in rows] == ["member@example.com", HOME_RECIPIENT["contact"]]
    assert all(r.channel == "email" for r in rows)
    assert all("1Z-TEST-1" in r.body for r in rows)

    shipped = client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()
    assert shipped["status"] == ORDER_SHIPPED
    assert shipped["tracking_number"] == "1Z-TEST-1"


def test_repeated_webhook_sends_nothing_new(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"]), headers=_secret())
    again = client.post(HOOK, json=_tracking(order["ref"]), headers=_secret())
    assert again.status_code == 200
    assert again.json()["messages_recorded"] == 0
    assert len(_tracking_rows(db)) == 2


def test_a_new_tracking_number_on_an_order_that_has_one_sends_nothing(client, db):
    # section 14, rule 4: held for the People team and the warehouse; no email until a person approves
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "1Z-TEST-1"), headers=_secret())
    held = client.post(HOOK, json=_tracking(order["ref"], "1Z-TEST-2"), headers=_secret())
    assert held.status_code == 200
    assert held.json()["result"] == "tracking_flagged"
    assert held.json()["messages_recorded"] == 0
    assert len(_tracking_rows(db)) == 2


def test_unknown_order_and_cancelled_order_are_refused(client):
    assert client.post(HOOK, json=_tracking("MRC-9999"), headers=_secret()).status_code == 404

    order = _place(client)
    assert client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER)).status_code == 200
    response = client.post(HOOK, json=_tracking(order["ref"]), headers=_secret())
    assert response.status_code == 409


def test_stock_webhook_updates_on_hand_and_is_visible(client, db):
    response = client.post(
        HOOK,
        json={"type": "stock", "sku": "CG-HOOD-BLK-XL", "on_hand": 9, "lead_time_days": 0},
        headers=_secret(),
    )
    assert response.status_code == 200
    assert response.json() == {"result": "stock_recorded", "sku": "CG-HOOD-BLK-XL", "on_hand": 9}
    db.expire_all()
    assert db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-XL")).on_hand == 9
