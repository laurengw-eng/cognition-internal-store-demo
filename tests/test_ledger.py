"""Budget ledger and refund on cancel: charges per line, reversals on cancel, spend from the ledger.

Dates are pinned (placed_at and as_of), so the month and year checks do not depend on the real clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.constants import ORDER_CANCELLED, ORDER_PLACED
from app.db import utcnow
from app.errors import ApiError
from app.models import Flag, LedgerEntry, Order, User
from app.services.kpis import spend_by_team
from app.services.ledger import write_charges
from app.services.orders import cancel_order, create_cart, place_order, sender_defaults
from tests.support import HOME_RECIPIENT, MEMBER, PEOPLE, H, make_cart, order_body

# Unit costs from seed.py: T-shirt 1100, hoodie 3800.
TEE_COST = 1100
HOODIE_COST = 3800
TEAM = "Marketing"  # the member's team


def _entries(db, order_id: int) -> list[LedgerEntry]:
    return list(db.scalars(select(LedgerEntry).where(LedgerEntry.order_id == order_id).order_by(LedgerEntry.id)))


def _place_api(client, email: str = MEMBER, lines=(("CG-TEE-BLK-M", 2),)) -> dict:
    cart_id = make_cart(client, email, list(lines))
    response = client.post("/api/orders", json=order_body(cart_id), headers=H(email))
    assert response.status_code == 201, response.text
    return response.json()


def _place_at(db, settings, email: str, lines, placed_at: datetime) -> Order:
    """Place an order as of a chosen moment (the service takes `now`), for the month and year tests."""
    user = db.scalar(select(User).where(User.email == email))
    cart = create_cart(db, user, [{"sku": sku, "quantity": qty} for sku, qty in lines], now=placed_at)
    return place_order(
        db,
        user=user,
        cart=cart,
        sender=sender_defaults(user),
        recipient=dict(HOME_RECIPIENT),
        date_needed=(placed_at + timedelta(days=30)).date(),
        purpose=None,
        headcount=None,
        settings=settings,
        now=placed_at,
    )


def _team_spend(client, team: str, period: str, as_of: str) -> int:
    body = client.get("/api/admin/spend", params={"period": period, "as_of": as_of}, headers=H(PEOPLE)).json()
    return next((t["spend_cents"] for t in body["teams"] if t["team"] == team), 0)


def test_placing_writes_one_charge_per_line_at_unit_cost(client, db):
    order = _place_api(client, lines=[("CG-HOOD-GRY-M", 3), ("CG-TEE-BLK-M", 2)])
    rows = _entries(db, order["id"])

    assert [r.kind for r in rows] == ["charge", "charge"]
    assert sorted(r.amount for r in rows) == sorted([3 * HOODIE_COST, 2 * TEE_COST])
    assert {r.team for r in rows} == {TEAM}
    assert all(r.office == "San Francisco" for r in rows)
    assert sum(r.amount for r in rows) == db.get(Order, order["id"]).total_cost_cents


def test_flagged_order_is_charged_only_when_the_people_team_approves(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    order = client.post("/api/orders", json=order_body(cart_id, purpose="Launch", headcount=40), headers=H(MEMBER)).json()
    assert order["status"] == "flagged"
    assert _entries(db, order["id"]) == []

    flag_id = db.scalar(select(Flag.id).where(Flag.order_id == order["id"]))
    assert client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "approve"}, headers=H(PEOPLE)).status_code == 200

    rows = _entries(db, order["id"])
    assert sorted(r.amount for r in rows) == sorted([50 * HOODIE_COST, 51 * HOODIE_COST])
    assert all(r.kind == "charge" for r in rows)


def test_declined_flagged_order_is_never_charged(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER)).json()
    flag_id = db.scalar(select(Flag.id).where(Flag.order_id == order["id"]))
    client.post(f"/api/admin/flags/{flag_id}/decide", json={"decision": "decline"}, headers=H(PEOPLE))
    assert _entries(db, order["id"]) == []


def test_cancel_inside_the_window_reverses_the_charge_equal_and_opposite(client, db):
    order = _place_api(client, lines=[("CG-HOOD-GRY-M", 3)])
    before = _team_spend(client, TEAM, "month", _today())
    assert before == 3 * HOODIE_COST

    assert client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER)).status_code == 200

    rows = _entries(db, order["id"])
    charge, reversal = rows[0], rows[1]
    assert (charge.kind, reversal.kind) == ("charge", "reversal")
    assert reversal.amount == -charge.amount
    assert reversal.order_id == charge.order_id == order["id"]
    assert sum(r.amount for r in rows) == 0
    assert _team_spend(client, TEAM, "month", _today()) == 0


def test_cancelling_twice_is_idempotent_and_reverses_once(client, db):
    order = _place_api(client, lines=[("CG-HOOD-GRY-M", 3)])
    first = client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER))
    second = client.post(f"/api/orders/{order['id']}/cancel", headers=H(MEMBER))

    assert first.status_code == 200
    assert second.status_code == 200
    assert second.json()["status"] == ORDER_CANCELLED
    rows = _entries(db, order["id"])
    assert [r.kind for r in rows].count("reversal") == 1
    assert sum(r.amount for r in rows) == 0
    assert _team_spend(client, TEAM, "month", _today()) == 0


def test_cancel_after_the_cut_off_is_refused_and_reverses_nothing(client, db, settings):
    row = _place_at(db, settings, MEMBER, [("CG-TEE-BLK-M", 2)], datetime(2026, 10, 15, 9, 0, 0))
    user = db.scalar(select(User).where(User.email == MEMBER))
    late = row.cancel_cutoff + timedelta(minutes=1)

    with pytest.raises(ApiError) as refused:
        cancel_order(db, order=row, user=user, settings=settings, now=late)
    assert refused.value.status_code == 409
    assert [r.kind for r in _entries(db, row.id)] == ["charge"]
    assert row.status == ORDER_PLACED


def test_spend_month_and_year_count_earlier_months_and_reversals(client, db, settings):
    october = _place_at(db, settings, MEMBER, [("CG-TEE-BLK-M", 2)], datetime(2026, 10, 15, 9, 0, 0))
    december = _place_at(db, settings, MEMBER, [("CG-HOOD-GRY-M", 1)], datetime(2026, 12, 2, 9, 0, 0))
    oct_cost = 2 * TEE_COST
    dec_cost = HOODIE_COST

    assert _team_spend(client, TEAM, "month", "2026-10-20") == oct_cost
    assert _team_spend(client, TEAM, "month", "2026-12-17") == dec_cost
    assert _team_spend(client, TEAM, "year", "2026-12-17") == oct_cost + dec_cost

    # Cancel the October order inside the window, as of its own day: October nets to zero.
    user = db.scalar(select(User).where(User.email == MEMBER))
    cancel_order(db, order=october, user=user, settings=settings, now=october.placed_at + timedelta(minutes=2))
    assert _team_spend(client, TEAM, "month", "2026-10-20") == 0
    assert _team_spend(client, TEAM, "year", "2026-12-17") == dec_cost
    assert december.status == ORDER_PLACED


def test_spend_response_keeps_its_shape(client):
    body = client.get("/api/admin/spend", params={"period": "month", "as_of": "2026-12-17"}, headers=H(PEOPLE)).json()
    assert set(body) == {"period", "from", "to_exclusive", "total_cents", "teams", "month_over_month_increase_pct"}
    year = client.get("/api/admin/spend", params={"period": "year", "as_of": "2026-12-17"}, headers=H(PEOPLE)).json()
    assert set(year) == {"period", "from", "to_exclusive", "total_cents", "teams"}


def test_spend_is_read_from_the_ledger_not_the_orders(client, db, settings):
    order = _place_api(client, lines=[("CG-TEE-BLK-M", 2)])
    # Remove the charge from the ledger: spend must follow the ledger, even though the order still exists.
    db.query(LedgerEntry).filter(LedgerEntry.order_id == order["id"]).delete()
    db.commit()
    assert spend_by_team(db, datetime(2000, 1, 1), datetime(2100, 1, 1)) == {}


def test_idempotency_key_is_unique(client, db):
    order = _place_api(client)
    row = _entries(db, order["id"])[0]
    db.add(
        LedgerEntry(
            team=row.team,
            office=row.office,
            order_id=order["id"],
            amount=row.amount,
            kind="charge",
            created_at=row.created_at,
            idempotency_key=row.idempotency_key,
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_a_reversal_cannot_be_positive(client, db):
    order = _place_api(client)
    db.add(
        LedgerEntry(
            team=TEAM,
            office="San Francisco",
            order_id=order["id"],
            amount=100,
            kind="reversal",
            created_at=datetime(2026, 12, 17, 9, 0, 0),
            idempotency_key="reversal:bad",
        )
    )
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_write_charges_is_idempotent_per_line(client, db):
    order = _place_api(client, lines=[("CG-TEE-BLK-M", 2)])
    row = db.get(Order, order["id"])
    write_charges(db, row, now=datetime(2026, 12, 17, 9, 0, 0))
    db.commit()
    assert [r.kind for r in _entries(db, order["id"])] == ["charge"]


def _today() -> str:
    return utcnow().date().isoformat()
