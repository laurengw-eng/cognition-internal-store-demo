"""Warehouse webhook events are processed once per event ID (services/webhooks.py)."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import OutboxMessage, ReconciliationItem, Variant, WarehouseEvent, WebhookEvent
from tests.support import HOME_RECIPIENT, MEMBER, H, TEST_SECRET, make_cart, order_body

HOOK = "/api/webhooks/warehouse"


def _secret() -> dict[str, str]:
    return {"X-Warehouse-Secret": TEST_SECRET}


def _place(client) -> dict:
    cart_id = make_cart(client, MEMBER, [("CG-TEE-WHT-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201
    return response.json()


def _tracking(order_ref: str, event_id: str | None, number: str = "1Z-EVT-1") -> dict:
    body = {"type": "tracking", "order_ref": order_ref, "tracking_number": number, "carrier": "Sample carrier"}
    if event_id is not None:
        body["event_id"] = event_id
    return body


def _tracking_rows(db) -> list[OutboxMessage]:
    return list(db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "tracking").order_by(OutboxMessage.id)))


def test_same_tracking_event_twice_yields_one_email_to_sender_and_one_to_recipient(client, db):
    order = _place(client)
    body = _tracking(order["ref"], "evt-track-1")

    first = client.post(HOOK, json=body, headers=_secret())
    assert first.status_code == 200
    assert first.json()["messages_recorded"] == 2

    second = client.post(HOOK, json=body, headers=_secret())
    assert second.status_code == 200
    assert second.json()["result"] == "duplicate"

    rows = _tracking_rows(db)
    assert [r.recipient for r in rows] == ["member@example.com", HOME_RECIPIENT["contact"]]
    assert db.scalar(select(func.count(WebhookEvent.id)).where(WebhookEvent.event_id == "evt-track-1")) == 1


def test_repeated_event_id_with_a_different_payload_is_refused_and_changes_nothing(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-track-2", "1Z-FIRST"), headers=_secret())
    again = client.post(HOOK, json=_tracking(order["ref"], "evt-track-2", "1Z-SECOND"), headers=_secret())

    assert again.status_code == 409  # section 14, rule 2: refused, not accepted silently
    assert again.json()["result"] == "conflict"
    assert len(_tracking_rows(db)) == 2
    assert client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()["tracking_number"] == "1Z-FIRST"
    assert db.scalar(select(func.count(ReconciliationItem.id))) == 1


def test_a_new_event_id_for_the_same_tracking_number_still_sends_nothing_new(client, db):
    # The older protection still holds for a new event with the same tracking number.
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-track-3"), headers=_secret())
    other = client.post(HOOK, json=_tracking(order["ref"], "evt-track-4"), headers=_secret())
    assert other.json()["result"] == "tracking_recorded"
    assert other.json()["messages_recorded"] == 0
    assert len(_tracking_rows(db)) == 2


def test_repeated_stock_event_does_not_change_stock_again(client, db):
    first = {"type": "stock", "event_id": "evt-stock-1", "sku": "CG-HOOD-BLK-XL", "on_hand": 9, "lead_time_days": 0}
    later = {"type": "stock", "event_id": "evt-stock-2", "sku": "CG-HOOD-BLK-XL", "on_hand": 5, "lead_time_days": 0}
    assert client.post(HOOK, json=first, headers=_secret()).json()["result"] == "stock_recorded"
    assert client.post(HOOK, json=later, headers=_secret()).json()["on_hand"] == 5

    replay = client.post(HOOK, json=first, headers=_secret())
    assert replay.status_code == 200
    assert replay.json()["result"] == "duplicate"

    db.expire_all()
    assert db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-XL")).on_hand == 5
    assert db.scalar(select(func.count(WarehouseEvent.id)).where(WarehouseEvent.sku == "CG-HOOD-BLK-XL")) == 2


def test_a_failed_event_is_not_recorded_so_a_retry_is_processed(client, db):
    body = _tracking("MRC-2001", "evt-retry-1")
    missing = client.post(HOOK, json=body, headers=_secret())
    assert missing.status_code == 404
    assert db.scalar(select(func.count(WebhookEvent.id))) == 0

    _place(client)  # now MRC-2001 exists
    retried = client.post(HOOK, json=body, headers=_secret())
    assert retried.status_code == 200
    assert retried.json()["result"] == "tracking_recorded"
    assert retried.json()["messages_recorded"] == 2
    assert len(_tracking_rows(db)) == 2


def test_an_event_for_a_cancelled_order_is_refused_and_not_recorded(client, db):
    order = _place(client)
    assert client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER)).status_code == 200

    refused = client.post(HOOK, json=_tracking(order["ref"], "evt-cancelled-1"), headers=_secret())
    assert refused.status_code == 409
    assert db.scalar(select(func.count(WebhookEvent.id)).where(WebhookEvent.event_id == "evt-cancelled-1")) == 0


def test_event_id_is_unique_in_the_table(client, db):  # client starts the app, which creates the tables
    when = datetime(2026, 12, 17, 9, 0, 0)
    db.add(WebhookEvent(event_id="evt-dup", event_type="stock", result="stock_recorded", received_at=when))
    db.commit()
    db.add(WebhookEvent(event_id="evt-dup", event_type="tracking", result="tracking_recorded", received_at=when))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
