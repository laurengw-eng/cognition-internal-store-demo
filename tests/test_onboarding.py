"""Onboarding webhook and starter kits (DECISIONS.md, 'Added 17 Dec 2026 (onboarding)').

Covers: idempotency on event_id, consent off stores no sizes and drafts no kit, consent on drafts the
kit, the on-site and ship branches, the ship-by date, approval (ledger and stock), decline, check-off,
consent withdrawal, a changed start date, and the webhook's own guards.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from sqlalchemy import func, select

from app.constants import (
    FULFIL_ON_SITE,
    FULFIL_SHIP,
    ORDER_DECLINED,
    ORDER_DRAFT_PENDING,
    ORDER_PLACED,
    TASK_CANCELLED,
    TASK_DONE,
    TASK_OPEN,
    TODO_DONE,
    TODO_OPEN,
)
from app.models import Employee, LedgerEntry, OfficeStock, OnboardingTodo, Order, OutboxMessage, PeopleTask, Variant, WebhookEvent
from app.services.shipping import kit_ship_by
from app.services.warehouse import StubWarehouseClient
from tests.support import MEMBER, MANAGER, PEOPLE, H, onboard, onboarding_event

SF_START = date(2027, 1, 11)


def _kit_orders(db):
    return list(db.scalars(select(Order).where(Order.kind == "starter_kit").order_by(Order.id)))


def _tasks(db, status=None):
    stmt = select(PeopleTask).order_by(PeopleTask.id)
    if status:
        stmt = stmt.where(PeopleTask.status == status)
    return list(db.scalars(stmt))


def _variant(db, sku):
    return db.scalar(select(Variant).where(Variant.sku == sku))


# ---- idempotency and consent --------------------------------------------------------------


def test_the_same_event_twice_changes_nothing(client, db):
    first = onboard(client)
    assert first.status_code == 200, first.text
    assert first.json()["result"] == "onboarding_recorded"

    again = onboard(client)
    assert again.status_code == 200
    assert again.json()["result"] == "already_processed"

    assert db.scalar(select(func.count(Employee.id))) == 1
    assert db.scalar(select(func.count(OnboardingTodo.id))) == 1
    assert len(_kit_orders(db)) == 1
    kit_messages = db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "kit_assembly")).all()
    assert len(kit_messages) == 1  # SF holds the kit, so one assembly ping, not two
    assert db.scalar(select(func.count(WebhookEvent.id)).where(WebhookEvent.event_id == "ev-onboard-1")) == 1


def test_a_repeat_with_a_different_body_is_still_ignored(client, db):
    onboard(client)
    again = onboard(client, consent=False, sizes={"t_shirt": None, "hoodie": None})
    assert again.json()["result"] == "already_processed"
    employee = db.scalar(select(Employee).where(Employee.employee_id == "E-9001"))
    assert employee.consent is True
    assert employee.t_shirt_size == "M"


def test_consent_off_stores_the_employee_and_todo_but_no_sizes_and_no_kit(client, db):
    response = onboard(client, consent=False, sizes={"t_shirt": "M", "hoodie": "L"})
    assert response.status_code == 200
    assert response.json()["kit"] == {"status": "not_drafted"}

    employee = db.scalar(select(Employee).where(Employee.employee_id == "E-9001"))
    assert employee is not None
    assert employee.t_shirt_size is None and employee.hoodie_size is None
    todo = db.scalar(select(OnboardingTodo).where(OnboardingTodo.employee_id == employee.id))
    assert todo.status == TODO_OPEN and todo.consent is False
    assert _kit_orders(db) == []
    assert _tasks(db) == []


def test_consent_on_stores_sizes_and_drafts_the_kit_awaiting_approval(client, db):
    response = onboard(client)
    kit = response.json()["kit"]
    assert kit["status"] == ORDER_DRAFT_PENDING
    assert kit["fulfilment"] == FULFIL_ON_SITE

    employee = db.scalar(select(Employee).where(Employee.employee_id == "E-9001"))
    assert (employee.t_shirt_size, employee.hoodie_size) == ("M", "L")

    (order,) = _kit_orders(db)
    assert order.status == ORDER_DRAFT_PENDING
    assert order.placed_by_id is None
    assert sorted((line.variant.product.name, line.variant.size, line.quantity) for line in order.lines) == [
        ("Drink bottle", "One size", 1),
        ("Hoodie", "L", 1),
        ("T-shirt", "M", 1),
    ]
    assert order.total_cost_cents == 1800 + 3800 + 1100


def test_a_draft_kit_writes_no_charge_and_reserves_nothing(client, db):
    onboard(client)
    assert db.scalar(select(func.count(LedgerEntry.id))) == 0
    assert _variant(db, "CG-TEE-BLK-M").reserved == 0
    assert db.scalar(select(OfficeStock.reserved).where(OfficeStock.sku == "CG-TEE-BLK-M")) == 0


def test_bad_input_is_refused_before_the_event_is_claimed(client, db):
    bad_size = onboard(client, sizes={"t_shirt": "XXXL", "hoodie": "L"})
    assert bad_size.status_code == 422
    unknown_office = onboard(client, office="Mars")
    assert unknown_office.status_code == 422
    assert db.scalar(select(func.count(WebhookEvent.id))) == 0  # so the sender can retry the same event

    fixed = onboard(client)
    assert fixed.status_code == 200 and fixed.json()["result"] == "onboarding_recorded"


def test_the_webhook_needs_its_secret(client, app):
    body = onboarding_event()
    assert client.post("/api/webhooks/onboarding", json=body).status_code == 401
    assert client.post("/api/webhooks/onboarding", json=body, headers={"X-Onboarding-Secret": "wrong"}).status_code == 401
    app.state.settings = replace(app.state.settings, onboarding_webhook_secret="")
    assert client.post("/api/webhooks/onboarding", json=body, headers={"X-Onboarding-Secret": "x"}).status_code == 503


# ---- ship-by ------------------------------------------------------------------------------


def test_ship_by_works_back_from_the_start_date_in_business_days(app):
    settings = app.state.settings
    start = date(2027, 1, 11)  # a Monday
    us = ("US",)
    # Everything in stock: processing 1 + transit 5 + buffer 1 = 7 business days. New Year's Day is skipped.
    assert kit_ship_by(start, [0, 0, 0], settings, us) == date(2026, 12, 30)
    # The longest restock lead (21 days) sets the window: 1 + 21 + 1 = 23 business days.
    assert kit_ship_by(start, [0, 21, 0], settings, us) == date(2026, 12, 7)
    # A 3-day restock is shorter than the 5-day transit, so transit sets the window (the longer of the two).
    assert kit_ship_by(start, [3], settings, us) == date(2026, 12, 30)


def test_ship_by_skips_public_holidays_of_the_origin_and_the_destination(app):
    settings = app.state.settings
    # Start Mon 4 Jan 2027, window 7. Back over New Year's Day (both), Christmas (both), and Mon 28 Dec 2026,
    # which is the UK's observed Boxing Day. US only: 22 Dec. US and UK: one business day later, 21 Dec.
    assert kit_ship_by(date(2027, 1, 4), [0], settings, ("US",)) == date(2026, 12, 22)
    assert kit_ship_by(date(2027, 1, 4), [0], settings, ("US", "GB")) == date(2026, 12, 21)
    # A start with no holiday in its window is the plain count back: Mon 1 Feb 2027 gives Thu 21 Jan.
    assert kit_ship_by(date(2027, 2, 1), [0], settings, ("US", "GB")) == date(2027, 1, 21)


def test_ship_by_uses_the_warehouse_lead_time_of_the_out_of_stock_hoodie(client, db):
    # London has no office stock, so the kit ships. The black XL hoodie has a 21-day restock lead from the warehouse API.
    # Origin US and destination GB: 1 + 21 + 1 = 23 business days back from Mon 11 Jan 2027, skipping both countries' holidays.
    onboard(client, office="London", sizes={"t_shirt": "M", "hoodie": "XL"}, start_date="2027-01-11")
    (order,) = _kit_orders(db)
    assert order.fulfilment == FULFIL_SHIP
    assert order.ship_by == date(2026, 12, 4)
    (task,) = _tasks(db, TASK_OPEN)
    assert task.title == "Ship kit by 2026-12-04"


# ---- the two branches ---------------------------------------------------------------------


def test_on_site_branch_creates_an_assembly_task_and_pings_the_people_team(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    assert order.fulfilment == FULFIL_ON_SITE
    assert order.ship_by is None
    assert order.recipient_location_type == "office"
    (task,) = _tasks(db, TASK_OPEN)
    assert task.title == "Assemble onboarding kit on site, office San Francisco, by 2027-01-11"
    (ping,) = db.scalars(select(OutboxMessage).where(OutboxMessage.kind == "kit_assembly")).all()
    assert ping.channel == "people_team"


def test_ship_branch_creates_a_ship_task_and_no_ping(client, db):
    onboard(client, office="London")
    (order,) = _kit_orders(db)
    assert order.fulfilment == FULFIL_SHIP
    assert order.ship_by == date(2026, 12, 30)
    assert order.to_office is False
    (task,) = _tasks(db, TASK_OPEN)
    assert task.title == "Ship kit by 2026-12-30"
    assert db.scalar(select(func.count(OutboxMessage.id)).where(OutboxMessage.kind == "kit_assembly")) == 0


def test_a_partly_stocked_office_ships_the_kit(client, db):
    # One item missing at the office means the whole kit ships.
    db.scalar(select(OfficeStock).where(OfficeStock.sku == "CG-HOOD-BLK-L")).on_hand = 0  # the default hoodie is L
    db.commit()
    onboard(client)
    (order,) = _kit_orders(db)
    assert order.fulfilment == FULFIL_SHIP


# ---- approval, decline, check-off ---------------------------------------------------------


def test_approval_reserves_stock_writes_the_ledger_and_places_the_order(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    response = client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    assert response.status_code == 200, response.text
    assert response.json()["status"] == ORDER_PLACED

    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.order_id == order.id)).all()
    assert sorted(e.amount for e in entries) == [1100, 1800, 3800]
    assert {e.kind for e in entries} == {"charge"}
    assert sum(e.amount for e in entries) == 6700
    assert db.scalar(select(OfficeStock.reserved).where(OfficeStock.sku == "CG-TEE-BLK-M")) == 1


def test_approving_twice_is_refused(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    again = client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    assert again.status_code == 409
    assert db.scalar(select(func.count(LedgerEntry.id))) == 3  # charged once


def test_an_out_of_stock_item_blocks_approval(client, db):
    onboard(client, office="London", sizes={"t_shirt": "M", "hoodie": "XL"})
    (order,) = _kit_orders(db)
    response = client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    assert response.status_code == 409
    assert response.json()["message"] == (
        "CG-HOOD-BLK-XL (Hoodie Black XL) is out of stock, so this kit cannot be approved yet."
    )
    assert db.scalar(select(func.count(LedgerEntry.id))) == 0


def test_decline_closes_the_draft_and_its_task(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    response = client.post(f"/api/admin/starter-kits/{order.id}/decline", json={"note": "Duplicate starter"}, headers=H(PEOPLE))
    assert response.status_code == 200
    assert response.json()["status"] == ORDER_DECLINED
    assert _tasks(db, TASK_CANCELLED)
    assert _tasks(db, TASK_OPEN) == []
    assert db.scalar(select(func.count(LedgerEntry.id))) == 0


def test_a_kit_task_cannot_be_checked_off_before_approval(client, db):
    onboard(client)
    (task,) = _tasks(db, TASK_OPEN)
    response = client.post(f"/api/admin/tasks/{task.id}/check-off", headers=H(PEOPLE))
    assert response.status_code == 409


def test_checking_off_the_kit_task_marks_the_onboarding_appropriately_onboarded(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    (task,) = _tasks(db, TASK_OPEN)

    response = client.post(f"/api/admin/tasks/{task.id}/check-off", headers=H(PEOPLE))
    assert response.status_code == 200
    assert response.json()["status"] == TASK_DONE
    todo = db.scalar(select(OnboardingTodo))
    assert todo.status == "appropriately_onboarded"


def test_checking_off_the_onboarding_todo_directly_works_when_there_is_no_kit(client, db):
    onboard(client, consent=False, sizes={"t_shirt": None, "hoodie": None})
    todo = db.scalar(select(OnboardingTodo))
    response = client.post(f"/api/admin/onboarding/{todo.id}/check-off", headers=H(PEOPLE))
    assert response.status_code == 200
    assert response.json()["status"] == TODO_DONE


def test_check_offs_are_for_the_people_team_only(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    (task,) = _tasks(db, TASK_OPEN)
    assert client.post(f"/api/admin/tasks/{task.id}/check-off", headers=H(MEMBER)).status_code == 403
    assert client.post(f"/api/admin/tasks/{task.id}/check-off", headers=H(MANAGER)).status_code == 403
    assert client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(MANAGER)).status_code == 403


def test_withdrawing_consent_declines_an_open_draft_and_removes_sizes(client, db):
    onboard(client)
    response = onboard(client, event_id="ev-onboard-2", consent=False, sizes={"t_shirt": None, "hoodie": None})
    assert response.json()["kit"] == {"status": "not_drafted"}
    (order,) = _kit_orders(db)
    assert order.status == ORDER_DECLINED
    employee = db.scalar(select(Employee).where(Employee.employee_id == "E-9001"))
    assert employee.t_shirt_size is None and employee.consent is False
    assert _tasks(db, TASK_OPEN) == []


def test_a_changed_start_date_moves_the_open_draft_and_its_task(client, db):
    onboard(client, office="London")  # ship branch
    onboard(client, event_id="ev-onboard-2", office="London", start_date="2027-02-01")
    (order,) = _kit_orders(db)
    assert order.date_needed == date(2027, 2, 1)
    assert order.ship_by == date(2027, 1, 21)
    (task,) = _tasks(db, TASK_OPEN)
    assert task.title == "Ship kit by 2027-01-21"
    assert [t.status for t in _tasks(db, TASK_CANCELLED)] == [TASK_CANCELLED]
    todo = db.scalar(select(OnboardingTodo))
    assert todo.start_date == date(2027, 2, 1)


def test_the_people_team_sees_the_onboarding_list_and_members_do_not(client, db):
    onboard(client)
    listing = client.get("/api/admin/onboarding", headers=H(PEOPLE)).json()
    assert listing[0]["name"] == "Test Starter"
    assert listing[0]["kit"]["status"] == ORDER_DRAFT_PENDING
    assert client.get("/api/admin/onboarding", headers=H(MEMBER)).status_code == 403
    assert client.get("/api/admin/tasks", headers=H(MANAGER)).status_code == 403


def test_cancelling_an_approved_on_site_kit_gives_its_office_stock_back(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    assert db.scalar(select(OfficeStock.reserved).where(OfficeStock.sku == "CG-TEE-BLK-M")) == 1
    response = client.post(f"/api/orders/{order.id}/cancel", headers=H(PEOPLE))
    assert response.status_code == 200, response.text
    assert db.scalar(select(OfficeStock.reserved).where(OfficeStock.sku == "CG-TEE-BLK-M")) == 0
    assert db.scalar(select(func.count(LedgerEntry.id)).where(LedgerEntry.kind == "reversal")) == 3


# ---- owner's answers 2 and 3 (17 Dec 2026) ----------------------------------------------


def test_the_restock_lead_time_is_asked_of_the_warehouse_api_not_read_from_the_store(client, db):
    # The store holds a stale figure (99 days). The API says 0 for this SKU. The API's answer is the one used.
    db.scalar(select(Variant).where(Variant.sku == "CG-HOOD-BLK-XL")).lead_time_days = 99
    db.commit()
    client.app.state.warehouse = StubWarehouseClient(lead_times={"CG-HOOD-BLK-XL": 0})
    onboard(client, office="London", sizes={"t_shirt": "M", "hoodie": "XL"})
    (order,) = _kit_orders(db)
    # 0 days restock, so transit (5) sets the window: 1 + 5 + 1 = 7 business days back from Mon 11 Jan 2027.
    assert order.ship_by == date(2026, 12, 30)


def test_an_item_with_no_api_lead_time_cannot_be_approved_until_the_api_has_one(client, db):
    # This SKU is in stock, so only the missing lead time can block the approval.
    client.app.state.warehouse = StubWarehouseClient(unknown={"CG-HOOD-BLK-L"})
    onboard(client, office="London", sizes={"t_shirt": "M", "hoodie": "L"})
    (order,) = _kit_orders(db)
    assert order.ship_by is None
    (task,) = _tasks(db, TASK_OPEN)
    assert task.title == "Ship kit: no restock lead time from the warehouse for CG-HOOD-BLK-L"

    blocked = client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    assert blocked.status_code == 409
    assert blocked.json()["message"] == (
        "No restock lead time from the warehouse for CG-HOOD-BLK-L, so this kit cannot be approved yet."
    )
    assert db.scalar(select(func.count(LedgerEntry.id))) == 0

    # The API gets a figure. Approval now works out the ship-by from it, and updates the open task.
    client.app.state.warehouse = StubWarehouseClient(lead_times={"CG-HOOD-BLK-L": 5})
    approved = client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    assert approved.status_code == 200, approved.text
    db.expire_all()  # the test session still holds the task from before approval
    assert order.ship_by == date(2026, 12, 30)
    assert [t.title for t in _tasks(db)] == ["Ship kit by 2026-12-30"]


def test_a_kit_is_paid_from_the_company_budget_and_attributed_to_the_people_team(client, db):
    onboard(client)
    (order,) = _kit_orders(db)
    client.post(f"/api/admin/starter-kits/{order.id}/approve", headers=H(PEOPLE))
    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.order_id == order.id)).all()
    assert {e.funding for e in entries} == {"company"}
    assert {e.team for e in entries} == {"People"}

    funding = client.get("/api/admin/spend/funding", params={"period": "month"}, headers=H(PEOPLE)).json()
    assert funding["company_funded_cents"] == 6700
    assert funding["team_funded_cents"] == 0
    spend = client.get("/api/admin/spend", params={"period": "month"}, headers=H(PEOPLE)).json()
    people = next(t for t in spend["teams"] if t["team"] == "People")
    assert people["spend_cents"] >= 6700  # attributed to People, as the owner asked


def test_a_standard_order_is_paid_from_its_team_budget(client, db):
    from tests.support import MEMBER as _MEMBER, make_cart as _cart, order_body as _body

    cart_id = _cart(client, _MEMBER, [("CG-TEE-BLK-M", 1)])
    client.post("/api/orders", json=_body(cart_id), headers=H(_MEMBER))
    entries = db.scalars(select(LedgerEntry)).all()
    assert entries and {e.funding for e in entries} == {"team"}
    funding = client.get("/api/admin/spend/funding", params={"period": "month"}, headers=H(PEOPLE)).json()
    assert funding["company_funded_cents"] == 0
    assert funding["team_funded_cents"] > 0
