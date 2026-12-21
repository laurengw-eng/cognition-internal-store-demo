"""Approval links in flag messages: a valid link approves once; a second approval, a wrong person, an expired or a
tampered link is refused; and the link carries no street address. The approval page is web/approve.html."""

from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import select

from app.config import Settings
from app.constants import FLAG_APPROVED, ORDER_PLACED, ROLE_MANAGER
from app.db import utcnow
from app.models import Flag, OutboxMessage, User
from app.services import approval
from tests.support import HOME_RECIPIENT, MANAGER, MEMBER, PEOPLE, H, make_cart, order_body

LINK = re.compile(r"https?://\S+")


def _outbox(db, kind: str) -> list[OutboxMessage]:
    return list(db.scalars(select(OutboxMessage).where(OutboxMessage.kind == kind)))


def _link_in(body: str) -> str:
    links = LINK.findall(body)
    assert len(links) == 1, f"a message carries one link, found {len(links)}"
    return links[0]


def _token_of(link: str) -> str:
    return parse_qs(urlsplit(link).query)["token"][0]


def _flag_of(link: str) -> int:
    return int(parse_qs(urlsplit(link).query)["flag"][0])


def _flagged_by_manager(client, db) -> tuple[int, str, str]:
    """The Recruiting manager orders 101 hoodies: flagged. Returns the flag id, the manager's link and the People team's."""
    cart_id = make_cart(client, MANAGER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(MANAGER))
    assert response.json()["status"] == "flagged"
    flag_id = db.scalars(select(Flag)).one().id
    manager_link = _link_in(_outbox(db, "flag_follow_up")[0].body)
    people_link = _link_in(_outbox(db, "flag")[0].body)
    return flag_id, manager_link, people_link


def _approve(client, flag_id: int, token: str, email: str):
    return client.post(f"/api/flags/{flag_id}/approve-by-link", json={"token": token}, headers=H(email))


def test_a_valid_link_approves_once_and_records_the_approver_and_time(client, db):
    flag_id, manager_link, _ = _flagged_by_manager(client, db)
    assert _flag_of(manager_link) == flag_id
    token = _token_of(manager_link)

    shown = client.get(f"/api/flags/{flag_id}/approval", params={"token": token}, headers=H(MANAGER))
    assert shown.status_code == 200
    assert shown.json()["status"] == "pending"
    assert shown.json()["event"]["ordering_team"] == "Recruiting"

    done = _approve(client, flag_id, token, MANAGER)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "approved"
    assert done.json()["decided_by"] == "Sample Manager"
    assert done.json()["decided_at"]

    db.expire_all()
    flag = db.get(Flag, flag_id)
    assert flag.status == FLAG_APPROVED
    assert flag.decided_by_id == db.scalar(select(User).where(User.email == MANAGER)).id
    assert flag.decided_at is not None
    assert flag.order.status == ORDER_PLACED


def test_a_second_approval_is_refused_with_who_approved_and_when(client, db):
    flag_id, manager_link, _ = _flagged_by_manager(client, db)
    token = _token_of(manager_link)
    assert _approve(client, flag_id, token, MANAGER).status_code == 200
    receipts_after_first = len(_outbox(db, "receipt"))

    again = _approve(client, flag_id, token, MANAGER)
    assert again.status_code == 409
    assert "already approved by Sample Manager" in again.json()["message"]

    db.expire_all()
    assert len(_outbox(db, "receipt")) == receipts_after_first  # nothing placed or sent a second time


def test_a_wrong_person_is_refused(client, db):
    flag_id, manager_link, _ = _flagged_by_manager(client, db)
    token = _token_of(manager_link)

    # The People team may approve, but this link was sent to the manager: refused, and the page says why.
    for email in (PEOPLE, MEMBER):
        shown = client.get(f"/api/flags/{flag_id}/approval", params={"token": token}, headers=H(email))
        assert shown.status_code == 403, email
        assert "sent to someone else" in shown.json()["message"]
        refused = _approve(client, flag_id, token, email)
        assert refused.status_code == 403, email

    db.expire_all()
    assert db.get(Flag, flag_id).status == "pending"


def test_a_manager_of_another_team_is_refused_even_with_a_link_to_them(client, db, app):
    flag_id, _, _ = _flagged_by_manager(client, db)
    other = User(email="other.manager@example.com", name="Other Manager", role=ROLE_MANAGER, team="Marketing")
    db.add(other)
    db.commit()
    token = approval.make_token(flag_id, other.id, issued_at=utcnow(), secret=app.state.settings.approval_link_secret)

    refused = _approve(client, flag_id, token, "other.manager@example.com")
    assert refused.status_code == 403
    assert "Only the manager of the ordering team" in refused.json()["message"]
    assert db.get(Flag, flag_id).status == "pending"


def test_an_expired_link_is_refused(client, db, app):
    flag_id, manager_link, _ = _flagged_by_manager(client, db)
    manager = db.scalar(select(User).where(User.email == MANAGER))
    expired = approval.make_token(
        flag_id, manager.id, issued_at=utcnow() - timedelta(hours=25), secret=app.state.settings.approval_link_secret
    )

    refused = _approve(client, flag_id, expired, MANAGER)
    assert refused.status_code == 403
    assert "expired" in refused.json()["message"]
    assert db.get(Flag, flag_id).status == "pending"


def test_a_link_is_good_for_24_hours(client, db, app):
    flag_id, _, _ = _flagged_by_manager(client, db)
    manager = db.scalar(select(User).where(User.email == MANAGER))
    recent = approval.make_token(
        flag_id, manager.id, issued_at=utcnow() - timedelta(hours=23), secret=app.state.settings.approval_link_secret
    )
    assert client.get(f"/api/flags/{flag_id}/approval", params={"token": recent}, headers=H(MANAGER)).status_code == 200


def test_a_tampered_link_is_refused(client, db):
    flag_id, manager_link, _ = _flagged_by_manager(client, db)
    token = _token_of(manager_link)
    flag_part, approver_part, expires_part, signature = token.split(".")
    # Each change keeps the rest of the token as it was: the flag, the approver, a later expiry, a changed signature.
    tampered = {
        "another flag": f"{int(flag_part) + 1}.{approver_part}.{expires_part}.{signature}",
        "another approver": f"{flag_part}.{int(approver_part) + 1}.{expires_part}.{signature}",
        "a later expiry": f"{flag_part}.{approver_part}.{int(expires_part) + 72 * 3600}.{signature}",
        "a changed signature": f"{flag_part}.{approver_part}.{expires_part}.{signature[:-1]}{'0' if signature[-1] != '0' else '1'}",
        "not a token": "not-a-token",
    }
    for label, bad in tampered.items():
        refused = _approve(client, flag_id, bad, MANAGER)
        assert refused.status_code == 403, label
        assert "not valid" in refused.json()["message"], label

    db.expire_all()
    assert db.get(Flag, flag_id).status == "pending"


def test_the_link_carries_no_street_address_and_one_link_per_message(client, db):
    _flagged_by_manager(client, db)
    street = HOME_RECIPIENT["address"]  # "7 Test Lane, Oakland, CA 94601"
    for kind in ("flag", "flag_follow_up"):
        for message in _outbox(db, kind):
            link = _link_in(message.body)  # exactly one link in the message
            assert "Test Lane" not in link and "94601" not in link and "Oakland" not in link, kind
            assert street not in message.body, kind
            parts = urlsplit(link)
            assert parts.path == "/approve.html"
            assert set(parse_qs(parts.query)) == {"flag", "token"}


def test_the_people_team_link_approves_the_queue_flag(client, db):
    flag_id, _, people_link = _flagged_by_manager(client, db)
    # The queue's link was sent to the People team: the manager cannot use it.
    assert _approve(client, flag_id, _token_of(people_link), MANAGER).status_code == 403
    assert db.get(Flag, flag_id).status == "pending"

    done = _approve(client, flag_id, _token_of(people_link), PEOPLE)
    assert done.status_code == 200, done.text
    assert done.json()["decided_by"] == "Sample People Team"


def test_a_declined_flag_cannot_be_approved_by_link(client, db):
    flag_id, manager_link, people_link = _flagged_by_manager(client, db)
    client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "decline"}, headers=H(PEOPLE))

    refused = _approve(client, flag_id, _token_of(people_link), PEOPLE)
    assert refused.status_code == 409
    assert "already declined" in refused.json()["message"]


def test_a_team_without_a_manager_gets_its_follow_up_in_the_queue_with_one_link(client, db):
    # The Marketing member has no manager on record: the follow-up goes to the People team queue, with one link.
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    fallback = _outbox(db, "flag_follow_up_no_manager")
    assert len(fallback) == 1
    link = _link_in(fallback[0].body)
    assert _flag_of(link) == db.scalars(select(Flag)).one().id


def test_the_link_base_comes_from_settings(client):
    settings = Settings(database_url="sqlite://", public_base_url="https://approvals.example.test/", approval_link_secret="x")
    link = approval.approval_link(settings, 7, 3, issued_at=utcnow())
    assert link.startswith("https://approvals.example.test/approve.html?flag=7&token=7.3.")
    assert "https://approvals.example.test//" not in link


def test_the_default_base_is_the_live_demo(client):
    settings = Settings(database_url="sqlite://")
    assert approval.approval_link(settings, 1, 1, issued_at=utcnow()).startswith(
        "https://cognition-internal-store-demo.vercel.app/approve.html?flag=1&token="
    )
