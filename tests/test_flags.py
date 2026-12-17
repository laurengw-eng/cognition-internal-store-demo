"""Flag threshold: an order with more than the threshold of one product is flagged for the People team."""

from __future__ import annotations

from sqlalchemy import select

from app.config import Settings
from app.constants import ORDER_DECLINED, ORDER_PLACED
from app.main import create_app
from app.models import Flag, OutboxMessage, Variant
from seed import seed_catalogue
from tests.support import MANAGER, MEMBER, PEOPLE, H, make_cart, order_body


def _outbox(db, kind: str) -> list[OutboxMessage]:
    return list(db.scalars(select(OutboxMessage).where(OutboxMessage.kind == kind)))


def test_order_above_threshold_is_flagged_with_context(client, db):
    # 50 + 51 black hoodies is 101 of one product, across two sizes.
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    response = client.post(
        "/api/orders",
        json=order_body(cart_id, purpose="Launch evening", headcount=45),
        headers=H(MEMBER),
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "flagged"
    assert body["flag"]["status"] == "pending"

    flag = db.scalars(select(Flag)).one()
    assert flag.breaches == {"Hoodie": 101}
    assert flag.context["purpose"] == "Launch evening"
    assert flag.context["headcount"] == 45
    assert flag.context["location"]["city"] == "Oakland"
    assert flag.context["date_needed"]

    queued = _outbox(db, "flag")
    assert len(queued) == 1
    assert queued[0].channel == "people_team"
    assert "Launch evening" in queued[0].body
    assert "Hoodie x 101" in queued[0].body


def test_exactly_the_threshold_is_not_flagged(client):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 50)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201
    assert response.json()["status"] == ORDER_PLACED


def test_threshold_counts_a_product_across_colours(client):
    # 60 black + 60 white T-shirts is 120 of one item: flagged.
    cart_id = make_cart(client, MANAGER, [("CG-TEE-BLK-M", 60), ("CG-TEE-WHT-M", 60)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MANAGER))
    assert response.json()["status"] == "flagged"


def test_threshold_is_configurable(settings):
    strict = Settings(database_url="sqlite://", warehouse_webhook_secret=settings.warehouse_webhook_secret, flag_threshold=10)
    app = create_app("sqlite://", strict)
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        with app.state.session_factory() as session:
            seed_catalogue(session)
        cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 11)])
        response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
        assert response.json()["status"] == "flagged"


def test_people_team_approval_places_the_order_and_sends_receipts(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER)).json()
    flag_id = db.scalars(select(Flag)).one().id
    assert _outbox(db, "receipt") == []

    decided = client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve", "note": "Real event"}, headers=H(PEOPLE))
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    assert decided.json()["decision_note"] == "Real event"

    after = client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()
    assert after["status"] == ORDER_PLACED
    receipts = _outbox(db, "receipt")
    assert {m.recipient for m in receipts} == {"member@example.com", "recipient@example.com"}


def test_people_team_decline_releases_stock_and_tells_the_team_manager_not_the_orderer(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER)).json()
    sku = db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-S"))
    assert sku.reserved == 50

    flag_id = db.scalars(select(Flag)).one().id
    client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "decline", "note": "Not needed"}, headers=H(PEOPLE))

    db.expire_all()
    assert client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()["status"] == ORDER_DECLINED
    assert db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-S")).reserved == 0
    # Owner's answer 8: the person who ordered is not contacted directly. Marketing has no manager on record,
    # so the People team queue gets the notice to follow up.
    assert not _outbox(db, "order_declined")
    assert not any(m.recipient == MEMBER for m in _outbox(db, "flag_declined_no_manager"))
    assert _outbox(db, "flag_declined_no_manager")


def test_only_people_team_decides_and_only_once(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    flag_id = db.scalars(select(Flag)).one().id

    assert client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve"}, headers=H(MEMBER)).status_code == 403
    assert client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve"}, headers=H(MANAGER)).status_code == 403
    assert client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve"}, headers=H(PEOPLE)).status_code == 200
    again = client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "decline"}, headers=H(PEOPLE))
    assert again.status_code == 409


def test_cancelling_a_flagged_order_closes_its_flag(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER)).json()
    flag_id = db.scalars(select(Flag)).one().id

    assert client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER)).status_code == 200
    db.expire_all()
    assert db.get(Flag, flag_id).status == "declined"

    late = client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve"}, headers=H(PEOPLE))
    assert late.status_code == 409
    assert client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()["status"] == "cancelled"



def test_a_flag_names_the_ordering_team_and_asks_its_manager_to_follow_up(client, db):
    # The manager (team Recruiting) orders 101 hoodies: flagged. The manager of Recruiting gets the follow-up.
    cart_id = make_cart(client, MANAGER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    client.post("/api/orders", json=order_body(cart_id), headers=H(MANAGER))

    queue = _outbox(db, "flag")
    assert len(queue) == 1
    assert "Ordering team: Recruiting" in queue[0].body
    assert "manager of Recruiting to follow up" in queue[0].body
    assert "manager@example.com" not in queue[0].body  # the flag names the team, not the person

    follow_up = _outbox(db, "flag_follow_up")
    assert len(follow_up) == 1
    assert follow_up[0].recipient == MANAGER
    assert follow_up[0].channel == "email"


def test_the_flag_context_names_the_team_not_the_person(client, db):
    cart_id = make_cart(client, MANAGER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    client.post("/api/orders", json=order_body(cart_id), headers=H(MANAGER))
    flag = db.scalars(select(Flag)).one()
    assert flag.context["sender_team"] == "Recruiting"
    assert "placed_by" not in flag.context
    assert MANAGER not in str(flag.context)
