"""Flag threshold: a large order goes through like any other order, and its flag is for visibility only.

Owner's decision (21 Dec 2026): there is no approval step. An order above the threshold is placed, charged and
receipted at once. Its flag records the breach, and the People team queue and the ordering team's manager are told
for visibility, with the event context and no street address. Nothing is asked of them, and nobody can approve or
decline a flag.
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.services import orders as orders_service
from app.config import Settings
from app.constants import FLAG_VISIBILITY, ORDER_PLACED
from app.main import create_app
from app.models import Flag, LedgerEntry, Order, OutboxMessage, Variant
from seed import seed_catalogue
from tests.support import HOME_RECIPIENT, MANAGER, MEMBER, PEOPLE, H, make_cart, order_body

FLAG_NOTICE = "Large order, flagged for visibility. No approval needed. The order has gone through."


def _outbox(db, kind: str) -> list[OutboxMessage]:
    return list(db.scalars(select(OutboxMessage).where(OutboxMessage.kind == kind)))


HOODIES = [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)]  # 101 of one product: over the threshold of 50
TEES = [("CG-TEE-BLK-S", 60), ("CG-TEE-BLK-M", 60)]  # 120 of one product


def _large_order(client, email: str = MEMBER, lines=HOODIES, **extra) -> dict:
    cart_id = make_cart(client, email, lines)
    response = client.post("/api/orders", json=order_body(cart_id, **extra), headers=H(email))
    assert response.status_code == 201, response.text
    return response.json()


def test_order_above_threshold_goes_through_and_is_flagged_for_visibility(client, db):
    order = _large_order(client, purpose="Launch evening", headcount=45)
    assert order["status"] == ORDER_PLACED
    assert order["flag"]["status"] == FLAG_VISIBILITY

    flag = db.scalars(select(Flag)).one()
    assert flag.breaches == {"Hoodie": 101}
    assert flag.context["purpose"] == "Launch evening"
    assert flag.context["headcount"] == 45
    assert flag.context["location"]["city"] == "Oakland"
    assert flag.context["date_needed"]

    queued = _outbox(db, "flag")
    assert len(queued) == 1
    assert queued[0].channel == "people_team"
    assert queued[0].body.splitlines()[0] == FLAG_NOTICE
    assert "Launch evening" in queued[0].body
    assert "Hoodie x 101" in queued[0].body


def test_a_large_order_is_charged_and_receipted_at_once_with_no_approval_step(client, db):
    order = _large_order(client)

    charges = db.scalars(select(LedgerEntry).where(LedgerEntry.order_id == order["id"])).all()
    assert charges and all(entry.kind == "charge" for entry in charges)
    assert sum(entry.amount for entry in charges) == db.get(Order, order["id"]).total_cost_cents

    receipts = _outbox(db, "receipt")
    assert {m.recipient for m in receipts} == {MEMBER, HOME_RECIPIENT["contact"]}

    # There is no decision route: nobody can approve or decline a flag, the People team included.
    flag_id = db.scalars(select(Flag.id)).one()
    for email in (PEOPLE, MANAGER, MEMBER):
        assert client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve"}, headers=H(email)).status_code == 404
    assert client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()["status"] == ORDER_PLACED


def test_a_flag_notice_has_no_approval_link_no_address_and_no_names(client, db):
    _large_order(client, purpose="Launch evening", headcount=45)

    # The queue notice, plus the ordering team's notice (to its manager, or to the queue when none is on record).
    notices = list(db.scalars(select(OutboxMessage).where(OutboxMessage.kind.startswith("flag"))))
    assert len(notices) == 2
    for notice in notices:
        assert FLAG_NOTICE in notice.body
        assert "approve" not in notice.body.lower()
        assert "token" not in notice.body.lower()
        assert "http" not in notice.body.lower()
        assert HOME_RECIPIENT["address"] not in notice.body
        assert HOME_RECIPIENT["name"] not in notice.body
        assert "@" not in notice.body


def test_the_flag_notice_names_the_team_and_is_for_the_manager_for_visibility_only(client, db):
    # The manager (team Recruiting) orders 120 T-shirts. The manager of Recruiting gets the notice, for visibility.
    _large_order(client, email=MANAGER, lines=TEES)

    queue = _outbox(db, "flag")
    assert len(queue) == 1
    assert "Ordering team: Recruiting" in queue[0].body
    assert "follow up" not in queue[0].body.lower()
    assert MANAGER not in queue[0].body  # the flag names the team, not the person

    notice = _outbox(db, "flag_follow_up")
    assert len(notice) == 1
    assert notice[0].recipient == MANAGER
    assert notice[0].channel == "email"
    assert notice[0].body.splitlines()[0] == FLAG_NOTICE


def test_the_flag_message_is_the_notice_text_the_people_team_queue_received(client, db):
    _large_order(client, purpose="Launch evening", headcount=45)
    queued = _outbox(db, "flag")
    flag = db.scalars(select(Flag)).one()

    # The Team and Admin pages show exactly the text the queue received (what the Slack post would carry).
    assert flag.context["message"] == queued[0].body
    from app.views import flag_out

    out = flag_out(flag, None)
    assert out["message"] == queued[0].body
    assert "message" not in out["context"]


def test_the_flag_context_names_the_team_not_the_person(client, db):
    _large_order(client, email=MANAGER, lines=TEES)
    flag = db.scalars(select(Flag)).one()
    assert flag.context["sender_team"] == "Recruiting"
    assert "placed_by" not in flag.context
    assert MANAGER not in str(flag.context)


def test_the_people_team_sees_every_flag_and_a_manager_sees_only_their_team(client):
    _large_order(client, email=MEMBER, purpose="Marketing event", headcount=40)
    _large_order(client, email=MANAGER, lines=TEES, purpose="Recruiting fair", headcount=30)

    people = client.get("/api/admin/flags", headers=H(PEOPLE)).json()
    assert len(people) == 2
    assert {f["status"] for f in people} == {FLAG_VISIBILITY}

    managers = client.get("/api/admin/flags", headers=H(MANAGER)).json()
    assert [f["context"]["sender_team"] for f in managers] == ["Recruiting"]
    assert all("decided_at" not in f and "decision_note" not in f for f in managers)


def test_cancelling_a_flagged_order_cancels_it_like_any_order(client, db):
    order = _large_order(client)
    flag_id = db.scalars(select(Flag.id)).one()

    assert client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER)).status_code == 200
    db.expire_all()
    assert client.get(f"/api/orders/{order['id']}", headers=H(MEMBER)).json()["status"] == "cancelled"
    assert db.get(Flag, flag_id).status == FLAG_VISIBILITY
    assert db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-S")).reserved == 0
    assert sum(e.amount for e in db.scalars(select(LedgerEntry).where(LedgerEntry.order_id == order["id"]))) == 0


def test_exactly_the_threshold_is_not_flagged(client, db):
    # Hoodies have a limit of 50 across all sizes and colours (constants.FLAG_THRESHOLDS): exactly 50 is not flagged.
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 25), ("CG-HOOD-BLK-M", 25)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    assert response.status_code == 201
    assert response.json()["status"] == ORDER_PLACED
    assert "flag" not in response.json()
    assert db.scalars(select(Flag)).all() == []


def test_threshold_counts_a_product_across_colours(client, db):
    # 60 black + 60 white T-shirts is 120 of one item: flagged, and still placed.
    cart_id = make_cart(client, MANAGER, [("CG-TEE-BLK-M", 60), ("CG-TEE-WHT-M", 60)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MANAGER))
    assert response.json()["status"] == ORDER_PLACED
    assert response.json()["flag"]["status"] == FLAG_VISIBILITY


def test_threshold_is_configurable(settings, monkeypatch):
    # Products with no limit of their own use the flat threshold from the settings.
    monkeypatch.setattr(orders_service, "FLAG_THRESHOLDS", {})
    strict = Settings(database_url="sqlite://", warehouse_webhook_secret=settings.warehouse_webhook_secret, flag_threshold=10)
    app = create_app("sqlite://", strict)

    with TestClient(app) as client:
        with app.state.session_factory() as session:
            seed_catalogue(session)
        cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 11)])
        response = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
        assert response.json()["status"] == ORDER_PLACED
        assert response.json()["flag"]["status"] == FLAG_VISIBILITY
