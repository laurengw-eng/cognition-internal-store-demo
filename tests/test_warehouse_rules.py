"""Warehouse update rules, owner's rule of 17 Dec 2026 (first-principles.md section 14).

Rule 1: same event ID, identical details: ignored, answered 'duplicate'.
Rule 2: same event ID, different details: 409, and a reconciliation item for the People team and the warehouse.
Rule 3: blank tracking number becomes a number: the normal first update, emails to sender and recipient.
Rule 4: same order, a new tracking number replacing one: nothing sent to sender or recipient; a flag is held.
Rule 5: phase one. The held flag reaches the People team, and no email leaves until a person approves it.
"""

from __future__ import annotations

from sqlalchemy import func, select, text

from app.constants import RECON_APPROVED, RECON_DECLINED, RECON_EVENT_CONFLICT, RECON_OPEN, RECON_TRACKING_REPLACED
from app.db import init_db, make_engine
from app.models import Order, OutboxMessage, ReconciliationItem, Variant, WebhookEvent
from tests.support import HOME_RECIPIENT, MEMBER, PEOPLE, H, TEST_SECRET, make_cart, order_body

HOOK = "/api/webhooks/warehouse"
RECON = "/api/admin/reconciliations"


def _secret() -> dict[str, str]:
    return {"X-Warehouse-Secret": TEST_SECRET}


def _place(client) -> dict:
    cart_id = make_cart(client, MEMBER, [("CG-TEE-WHT-M", 2)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201
    return response.json()


def _tracking(order_ref: str, event_id: str | None, number: str = "1Z-RULE-1", carrier: str = "Sample carrier") -> dict:
    body = {"type": "tracking", "order_ref": order_ref, "tracking_number": number, "carrier": carrier}
    if event_id is not None:
        body["event_id"] = event_id
    return body


def _stock(event_id: str, on_hand: int) -> dict:
    return {"type": "stock", "event_id": event_id, "sku": "CG-HOOD-BLK-XL", "on_hand": on_hand, "lead_time_days": 0}


def _outbox(db, kind: str) -> list[OutboxMessage]:
    return list(db.scalars(select(OutboxMessage).where(OutboxMessage.kind == kind).order_by(OutboxMessage.id)))


def _tracking_rows(db) -> list[OutboxMessage]:
    return _outbox(db, "tracking")


def _items(db, kind: str) -> list[ReconciliationItem]:
    return list(db.scalars(select(ReconciliationItem).where(ReconciliationItem.kind == kind).order_by(ReconciliationItem.id)))


def _order_json(client, order: dict) -> dict:
    return client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()


# ---- Rule 1: same ID, identical details ----------------------------------------------------------------------------


def test_rule1_identical_tracking_repeat_is_a_duplicate_and_changes_nothing(client, db):
    order = _place(client)
    first = client.post(HOOK, json=_tracking(order["ref"], "evt-r1-track"), headers=_secret())
    assert first.json()["messages_recorded"] == 2
    outbox_before = db.scalar(select(func.count(OutboxMessage.id)))

    repeat = client.post(HOOK, json=_tracking(order["ref"], "evt-r1-track"), headers=_secret())

    assert repeat.status_code == 200
    assert repeat.json()["result"] == "duplicate"
    assert db.scalar(select(func.count(OutboxMessage.id))) == outbox_before
    assert db.scalar(select(func.count(WebhookEvent.id)).where(WebhookEvent.event_id == "evt-r1-track")) == 1
    assert db.scalar(select(func.count(ReconciliationItem.id))) == 0


def test_rule1_identical_stock_repeat_is_a_duplicate_and_changes_nothing(client, db):
    assert client.post(HOOK, json=_stock("evt-r1-stock", 9), headers=_secret()).json()["result"] == "stock_recorded"
    repeat = client.post(HOOK, json=_stock("evt-r1-stock", 9), headers=_secret())

    assert repeat.status_code == 200
    assert repeat.json()["result"] == "duplicate"
    db.expire_all()
    assert db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-XL")).on_hand == 9


# ---- Rule 2: same ID, different details ----------------------------------------------------------------------------


def test_rule2_same_id_with_different_details_is_409_and_opens_a_reconciliation_item(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-r2-track", carrier="Carrier A"), headers=_secret())

    conflict = client.post(HOOK, json=_tracking(order["ref"], "evt-r2-track", carrier="Carrier B"), headers=_secret())

    assert conflict.status_code == 409
    body = conflict.json()
    assert body["result"] == "conflict"
    items = _items(db, RECON_EVENT_CONFLICT)
    assert len(items) == 1
    assert body["reconciliation_id"] == items[0].id
    assert items[0].status == RECON_OPEN
    assert items[0].details["carrier"] == "Carrier B"
    # the item goes to the People team and to the warehouse, as flags do
    surfaced = {row.channel for row in db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "reconciliation"))}
    assert surfaced == {"people_team", "warehouse"}
    # the update was not applied: the order keeps its first carrier, and only the first event's emails exist
    assert _order_json(client, order)["tracking_number"] == "1Z-RULE-1"
    assert len(_tracking_rows(db)) == 2


def test_rule2_applies_to_stock_events_too(client, db):
    client.post(HOOK, json=_stock("evt-r2-stock", 9), headers=_secret())
    conflict = client.post(HOOK, json=_stock("evt-r2-stock", 4), headers=_secret())

    assert conflict.status_code == 409
    assert len(_items(db, RECON_EVENT_CONFLICT)) == 1
    db.expire_all()
    assert db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-XL")).on_hand == 9


# ---- Rule 3: blank tracking becomes a number --------------------------------------------------------------------------


def test_rule3_blank_tracking_becoming_a_number_sends_the_tracking_emails(client, db):
    order = _place(client)
    assert _order_json(client, order)["tracking_number"] is None

    response = client.post(HOOK, json=_tracking(order["ref"], "evt-r3-first", "1Z-FIRST-EVER"), headers=_secret())

    assert response.status_code == 200
    assert response.json()["result"] == "tracking_recorded"
    assert response.json()["messages_recorded"] == 2
    rows = _tracking_rows(db)
    assert [r.recipient for r in rows] == [MEMBER, HOME_RECIPIENT["contact"]]
    assert all("1Z-FIRST-EVER" in r.body for r in rows)
    assert _order_json(client, order)["tracking_number"] == "1Z-FIRST-EVER"
    assert db.scalar(select(func.count(ReconciliationItem.id))) == 0


# ---- Rule 4: a new number replacing an existing one ----------------------------------------------------------------


def test_rule4_new_number_on_an_identical_order_sends_nothing_and_holds_a_flag(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-r4-first", "1Z-OLD"), headers=_secret())
    emails_before = len(_tracking_rows(db))

    replaced = client.post(HOOK, json=_tracking(order["ref"], "evt-r4-second", "1Z-NEW"), headers=_secret())

    assert replaced.status_code == 200
    assert replaced.json()["result"] == "tracking_flagged"
    assert replaced.json()["messages_recorded"] == 0
    assert len(_tracking_rows(db)) == emails_before
    assert all("1Z-NEW" not in r.body for r in _tracking_rows(db))
    assert _order_json(client, order)["tracking_number"] == "1Z-OLD"  # the order keeps the number it had

    items = _items(db, RECON_TRACKING_REPLACED)
    assert len(items) == 1
    assert items[0].status == RECON_OPEN
    assert items[0].details["tracking_number"] == "1Z-NEW"
    assert items[0].details["previous_tracking_number"] == "1Z-OLD"
    assert replaced.json()["reconciliation_id"] == items[0].id
    assert "You have just sent a new tracking number" in items[0].summary
    surfaced = {row.channel for row in db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "reconciliation"))}
    assert surfaced == {"people_team", "warehouse"}


def test_rule4_a_repeat_of_the_same_replacement_does_not_open_a_second_item(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-r4-a"), headers=_secret())
    client.post(HOOK, json=_tracking(order["ref"], "evt-r4-b", "1Z-NEW"), headers=_secret())
    client.post(HOOK, json=_tracking(order["ref"], "evt-r4-c", "1Z-NEW"), headers=_secret())

    assert len(_items(db, RECON_TRACKING_REPLACED)) == 1


# ---- Rule 5: nothing is emailed until a person approves -------------------------------------------------------------


def test_rule5_nothing_is_emailed_until_a_person_approves_the_flag(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5-first", "1Z-OLD"), headers=_secret())
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5-second", "1Z-NEW"), headers=_secret())
    item_id = _items(db, RECON_TRACKING_REPLACED)[0].id

    queue = client.get(RECON, headers=H(PEOPLE))
    assert queue.status_code == 200
    assert [row["id"] for row in queue.json()] == [item_id]
    assert queue.json()[0]["order_ref"] == order["ref"]
    assert client.get(RECON, headers=H(MEMBER)).status_code == 403

    assert len(_tracking_rows(db)) == 2  # still only the first number's emails

    approved = client.post(f"{RECON}/{item_id}/decide", json={"decision": "approve", "note": "confirmed"}, headers=H(PEOPLE))
    assert approved.status_code == 200
    assert approved.json()["status"] == RECON_APPROVED
    assert _order_json(client, order)["tracking_number"] == "1Z-NEW"
    new_rows = [r for r in _tracking_rows(db) if "1Z-NEW" in r.body]
    assert [r.recipient for r in new_rows] == [MEMBER, HOME_RECIPIENT["contact"]]

    again = client.post(f"{RECON}/{item_id}/decide", json={"decision": "approve"}, headers=H(PEOPLE))
    assert again.status_code == 409
    assert len(_tracking_rows(db)) == 4


def test_rule5_a_declined_flag_sends_nothing_and_the_order_keeps_its_number(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5d-first", "1Z-OLD"), headers=_secret())
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5d-second", "1Z-NEW"), headers=_secret())
    item_id = _items(db, RECON_TRACKING_REPLACED)[0].id

    declined = client.post(f"{RECON}/{item_id}/decide", json={"decision": "decline", "note": "wrong order"}, headers=H(PEOPLE))

    assert declined.json()["status"] == RECON_DECLINED
    assert len(_tracking_rows(db)) == 2
    assert _order_json(client, order)["tracking_number"] == "1Z-OLD"


def test_rule5_a_conflicting_event_is_never_approved_into_the_order(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5c", "1Z-FIRST"), headers=_secret())
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5c", "1Z-SECOND"), headers=_secret())
    item_id = _items(db, RECON_EVENT_CONFLICT)[0].id

    refused = client.post(f"{RECON}/{item_id}/decide", json={"decision": "approve"}, headers=H(PEOPLE))

    assert refused.status_code == 409
    assert _order_json(client, order)["tracking_number"] == "1Z-FIRST"
    assert len(_tracking_rows(db)) == 2


def test_rule5_an_approval_is_refused_if_the_order_changed_since_the_flag(client, db):
    order = _place(client)
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5x-a", "1Z-A"), headers=_secret())
    client.post(HOOK, json=_tracking(order["ref"], "evt-r5x-b", "1Z-B"), headers=_secret())
    item_id = _items(db, RECON_TRACKING_REPLACED)[0].id
    # the order's number moves on by other means before a person decides
    db.get(Order, order["id"]).tracking_number = "1Z-SOMEWHERE-ELSE"
    db.commit()

    refused = client.post(f"{RECON}/{item_id}/decide", json={"decision": "approve"}, headers=H(PEOPLE))

    assert refused.status_code == 409
    assert _order_json(client, order)["tracking_number"] == "1Z-SOMEWHERE-ELSE"


# ---- Existing databases ---------------------------------------------------------------------------------------------


def test_an_existing_database_gains_the_details_column_and_keeps_its_rows(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'before.db'}")
    with engine.begin() as conn:  # the webhook_events table as it was before payload_hash
        conn.execute(
            text(
                "CREATE TABLE webhook_events (id INTEGER PRIMARY KEY, event_id VARCHAR(100) NOT NULL UNIQUE, "
                "event_type VARCHAR(20) NOT NULL, result VARCHAR(40) NOT NULL, received_at DATETIME NOT NULL)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO webhook_events (event_id, event_type, result, received_at) "
                "VALUES ('evt-before', 'tracking', 'tracking_recorded', '2026-12-16 09:00:00')"
            )
        )

    init_db(engine)

    with engine.connect() as conn:
        columns = {row[1] for row in conn.execute(text("PRAGMA table_info(webhook_events)"))}
        rows = conn.execute(text("SELECT event_id, result, payload_hash FROM webhook_events")).all()
        tables = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    assert "payload_hash" in columns
    assert rows == [("evt-before", "tracking_recorded", None)]
    assert "reconciliation_items" in tables
