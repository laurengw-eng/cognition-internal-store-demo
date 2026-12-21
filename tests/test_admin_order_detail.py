"""The flagged order's detail (GET /api/admin/orders/{id}), read only.

Who sees what: the People team sees every order, with the recipient's street address. A manager sees an order from
their own team, without the address (the items, quantities, team, purpose, dates, headcount, city and location type
are shown). A manager of another team is refused, and so is a member. Nothing on this route changes an order.
"""

from __future__ import annotations

from sqlalchemy import select

from app.constants import ORDER_PLACED
from app.models import Flag
from tests.support import HOME_RECIPIENT, MANAGER, MEMBER, PEOPLE, H, make_cart, order_body

HOODIES = [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)]  # 101 of one product: flagged
TEES = [("CG-TEE-BLK-S", 60), ("CG-TEE-BLK-M", 60)]  # 120 of one product: flagged


def _flagged_order(client, email: str, lines, **extra) -> dict:
    cart_id = make_cart(client, email, lines)
    response = client.post("/api/orders", json=order_body(cart_id, **extra), headers=H(email))
    assert response.status_code == 201, response.text
    assert response.json()["flag"]["status"] == "visibility"
    return response.json()


def _detail(client, order_id: int, email: str):
    return client.get(f"/api/admin/orders/{order_id}", headers=H(email))


def test_a_manager_of_the_ordering_team_sees_the_items_and_the_address(client):
    order = _flagged_order(client, MANAGER, TEES, purpose="Recruiting fair", headcount=30)

    response = _detail(client, order["id"], MANAGER)
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["ref"] == order["ref"]
    assert body["sender_team"] == "Recruiting"
    assert body["status"] == ORDER_PLACED
    assert body["purpose"] == "Recruiting fair" and body["headcount"] == 30
    assert sorted((line["sku"], line["quantity"]) for line in body["lines"]) == [("CG-TEE-BLK-M", 60), ("CG-TEE-BLK-S", 60)]
    assert body["recipient"]["city"] == "Oakland"
    assert body["recipient"]["location_type"] == "home"
    assert body["flag"]["breaches"] == {"T-shirt": 120}

    # The street address is shown to the manager as well, so they can confirm it is correct.
    assert body["recipient"]["address"] == HOME_RECIPIENT["address"]
    assert "Test Lane" in response.text


def test_the_people_team_sees_the_recipient_address(client):
    order = _flagged_order(client, MEMBER, HOODIES, purpose="Marketing event", headcount=40)

    response = _detail(client, order["id"], PEOPLE)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["recipient"]["address"] == HOME_RECIPIENT["address"]
    assert body["sender_team"] == "Marketing"
    assert [(line["sku"], line["quantity"]) for line in body["lines"]] == [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)]


def test_a_manager_of_another_team_is_refused(client):
    # The Marketing member's order; the Recruiting manager is not its team's manager.
    order = _flagged_order(client, MEMBER, HOODIES)

    response = _detail(client, order["id"], MANAGER)
    assert response.status_code == 403
    assert "Hoodie" not in response.text
    assert HOME_RECIPIENT["address"] not in response.text


def test_a_member_is_refused_even_for_their_own_order(client):
    order = _flagged_order(client, MEMBER, HOODIES)
    assert _detail(client, order["id"], MEMBER).status_code == 403

    own_manager_order = _flagged_order(client, MANAGER, TEES)
    assert _detail(client, own_manager_order["id"], MEMBER).status_code == 403


def test_an_unknown_order_is_not_found(client):
    assert _detail(client, 999999, PEOPLE).status_code == 404
    assert _detail(client, 999999, MANAGER).status_code == 404


def test_the_orderer_is_shown_to_the_people_team_and_the_manager_but_recipient_contact_and_costs_are_not(client):
    # The Recruiting manager's own order: the orderer is the manager, so both roles see that name and email.
    order = _flagged_order(client, MANAGER, TEES)
    for email in (PEOPLE, MANAGER):
        body = _detail(client, order["id"], email).json()
        assert body["orderer"] == {"name": "Sample Manager", "email": MANAGER}

        text = _detail(client, order["id"], email).text
        assert HOME_RECIPIENT["contact"] not in text
        assert "contact" not in body["recipient"]
        assert "cost" not in text.lower()
        assert "placed_by" not in text
        assert "sender_email" not in text

    # A member's order: the orderer's name and email reach the People team and the ordering team's manager only.
    member_order = _flagged_order(client, MEMBER, HOODIES)
    people_body = _detail(client, member_order["id"], PEOPLE).json()
    assert people_body["orderer"]["email"] == MEMBER
    assert people_body["recipient"]["address"] == HOME_RECIPIENT["address"]
    assert HOME_RECIPIENT["contact"] not in _detail(client, member_order["id"], PEOPLE).text
    assert _detail(client, member_order["id"], MANAGER).status_code == 403


def test_the_detail_is_read_only(client, db):
    order = _flagged_order(client, MEMBER, HOODIES)
    flag_id = db.scalars(select(Flag.id)).one()
    before = _detail(client, order["id"], PEOPLE).json()

    # No edit, cancel or approve route on the detail: each is refused or not found, for every role.
    for email in (PEOPLE, MANAGER):
        assert client.post(f"/api/admin/orders/{order['id']}/cancel", headers=H(email)).status_code in (404, 405)
        assert client.post(f"/api/admin/orders/{order['id']}", json={"status": "cancelled"}, headers=H(email)).status_code in (404, 405)
        assert client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve"}, headers=H(email)).status_code == 404

    db.expire_all()
    assert _detail(client, order["id"], PEOPLE).json() == before
    assert before["status"] == ORDER_PLACED


def test_each_flag_links_to_its_order_detail(client):
    member_order = _flagged_order(client, MEMBER, HOODIES, purpose="Marketing event", headcount=40)
    manager_order = _flagged_order(client, MANAGER, TEES, purpose="Recruiting fair", headcount=30)

    people_flags = client.get("/api/admin/flags", headers=H(PEOPLE)).json()
    assert {f["order_ref"]: f["order_id"] for f in people_flags} == {
        member_order["ref"]: member_order["id"],
        manager_order["ref"]: manager_order["id"],
    }
    for flag in people_flags:
        detail = _detail(client, flag["order_id"], PEOPLE)
        assert detail.status_code == 200
        assert detail.json()["ref"] == flag["order_ref"]

    # A manager's own flag links to a detail the manager can open.
    manager_flags = client.get("/api/admin/flags", headers=H(MANAGER)).json()
    assert [f["order_id"] for f in manager_flags] == [manager_order["id"]]
    assert _detail(client, manager_flags[0]["order_id"], MANAGER).status_code == 200
