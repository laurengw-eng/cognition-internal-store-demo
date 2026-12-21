"""The screens added for the demo (web/): each page loads, and the API calls each page makes refuse the wrong roles.

Pages: My sizes (employee), Team (manager), and the People team's Onboarding, Starter kits, Tasks, Sizes import,
Employees and Reconciliation. DECISIONS.md, "Added 20 Dec 2026", and the roles table in section J.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from seed import SIZES_SHEET_PATH
from app.models import Employee
from tests.support import MANAGER, MEMBER, PEOPLE, TEST_SECRET, H, make_cart, onboard, order_body

NEW_PAGES = [
    "my-sizes.html",
    "team.html",
    "people-onboarding.html",
    "people-starter-kits.html",
    "people-tasks.html",
    "people-sizes-import.html",
    "people-employees.html",
    "people-reconciliation.html",
]

SHEET = SIZES_SHEET_PATH.read_bytes()
SHEET_HEADERS = {"Content-Type": "text/csv"}


def _import_sheet(client):
    response = client.post("/api/admin/sizes/import", content=SHEET, headers={**H(PEOPLE), **SHEET_HEADERS})
    assert response.status_code == 200, response.text


def _kits(client, email=PEOPLE):
    return [o for o in client.get("/api/orders", params={"all": "true"}, headers=H(email)).json() if o["kind"] == "starter_kit"]


def _people_only_get(client, path):
    """A GET the People team's pages make: refused for a member and a manager, allowed for the People team."""
    assert client.get(path, headers=H(MEMBER)).status_code == 403, path
    assert client.get(path, headers=H(MANAGER)).status_code == 403, path
    assert client.get(path, headers=H(PEOPLE)).status_code == 200, path


# ---- the pages load -------------------------------------------------------------------------


@pytest.mark.parametrize("page", NEW_PAGES)
def test_each_new_screen_returns_200(client, page):
    response = client.get(f"/{page}")
    assert response.status_code == 200, page
    assert response.headers["content-type"].startswith("text/html"), page


def test_the_import_page_offers_the_bundled_sample_sheet(client):
    # The page fetches assets/sizes_sheet_sample.csv; it must be the same file the seed imports.
    response = client.get("/assets/sizes_sheet_sample.csv")
    assert response.status_code == 200
    assert response.content == SHEET


# ---- My sizes (employee) ----------------------------------------------------------------------


def test_my_sizes_shows_the_members_own_row_and_no_one_else(client, db):
    _import_sheet(client)
    row = db.scalar(select(Employee).where(Employee.employee_id == "E-1001"))
    row.email = MEMBER  # the sheet has no email column; the demo seed links this row (services/sizes_sheet.py)
    db.commit()
    response = client.get("/api/me/sizes", headers=H(MEMBER))
    assert response.status_code == 200
    own = response.json()
    assert own["on_file"] is True and (own["t_shirt_size"], own["hoodie_size"]) == ("M", "L")
    for other in ("E-1002", "E-2001", "John Doe II", "Jane Doe"):
        assert other not in response.text


def test_my_sizes_cannot_be_pointed_at_another_row(client, db):
    _import_sheet(client)
    response = client.get("/api/me/sizes", params={"employee_id": "E-1002"}, headers=H(MEMBER))
    assert response.status_code == 200
    assert response.json()["on_file"] is False  # the member has no row; the other row is never read


# ---- Team (manager) ---------------------------------------------------------------------------


def test_the_team_page_gets_flags_and_headcount_for_managers_only(client):
    _import_sheet(client)
    assert client.get("/api/admin/flags", params={"status": "all"}, headers=H(MANAGER)).status_code == 200
    assert client.get("/api/admin/headcount", headers=H(MANAGER)).status_code == 200
    assert client.get("/api/admin/flags", params={"status": "all"}, headers=H(MEMBER)).status_code == 403
    assert client.get("/api/admin/headcount", headers=H(MEMBER)).status_code == 403


def test_a_manager_sees_only_their_own_teams_flags_and_no_costs(client):
    # The member's order is flagged for Marketing; the manager's own order is flagged for Recruiting.
    member_cart = make_cart(client, MEMBER, [("CG-HOOD-BLK-S", 50), ("CG-HOOD-BLK-M", 51)])
    member_order = client.post("/api/orders", json=order_body(member_cart, purpose="Marketing event", headcount=40), headers=H(MEMBER)).json()
    manager_cart = make_cart(client, MANAGER, [("CG-TEE-BLK-S", 60), ("CG-TEE-BLK-M", 60)])
    manager_order = client.post("/api/orders", json=order_body(manager_cart, purpose="Recruiting fair", headcount=30), headers=H(MANAGER)).json()
    assert member_order["status"] == "flagged" and manager_order["status"] == "flagged"

    flags = client.get("/api/admin/flags", params={"status": "all"}, headers=H(MANAGER)).json()
    assert [f["order_ref"] for f in flags] == [manager_order["ref"]]
    assert member_order["ref"] not in client.get("/api/admin/flags", params={"status": "all"}, headers=H(MANAGER)).text
    assert "cost" not in client.get("/api/admin/flags", params={"status": "all"}, headers=H(MANAGER)).text


def test_the_manager_headcount_has_counts_and_no_names(client):
    _import_sheet(client)
    text = client.get("/api/admin/headcount", headers=H(MANAGER)).text
    for forbidden in ("Jane", "John", "E-1002", "@"):
        assert forbidden not in text


# ---- People team: onboarding, starter kits, tasks ----------------------------------------------


def test_the_onboarding_queue_and_check_off_are_for_the_people_team(client, db):
    response = onboard(client, consent=False, sizes={"t_shirt": None, "hoodie": None})
    assert response.status_code == 200, response.text
    _people_only_get(client, "/api/admin/onboarding?status=all")
    queue = client.get("/api/admin/onboarding?status=all", headers=H(PEOPLE)).json()
    assert len(queue) == 1 and queue[0]["status"] == "open"
    todo_id = queue[0]["id"]
    assert client.post(f"/api/admin/onboarding/{todo_id}/check-off", headers=H(MANAGER)).status_code == 403
    assert client.post(f"/api/admin/onboarding/{todo_id}/check-off", headers=H(MEMBER)).status_code == 403
    done = client.post(f"/api/admin/onboarding/{todo_id}/check-off", headers=H(PEOPLE))
    assert done.status_code == 200 and done.json()["status"] == "appropriately_onboarded"


def test_starter_kits_are_listed_approved_and_overridden_by_the_people_team_only(client, db):
    assert onboard(client).status_code == 200
    (kit,) = _kits(client)
    assert kit["status"] == "draft_pending_approval"
    kit_id = kit["id"]

    for email in (MEMBER, MANAGER):
        assert client.post(f"/api/admin/starter-kits/{kit_id}/approve", headers=H(email)).status_code == 403
        assert client.post(f"/api/admin/starter-kits/{kit_id}/override", json={"note": "Move it", "office": "London"}, headers=H(email)).status_code == 403
    assert _kits(client, MANAGER) == []  # a manager's order list holds no starter kits

    # The override needs a note, and something to change.
    assert client.post(f"/api/admin/starter-kits/{kit_id}/override", json={"office": "London"}, headers=H(PEOPLE)).status_code == 422
    assert client.post(f"/api/admin/starter-kits/{kit_id}/override", json={"note": "   ", "office": "London"}, headers=H(PEOPLE)).status_code == 422
    assert client.post(f"/api/admin/starter-kits/{kit_id}/override", json={"note": "Only a note"}, headers=H(PEOPLE)).status_code == 422

    changed = client.post(f"/api/admin/starter-kits/{kit_id}/override", json={"note": "Starts in London", "office": "London"}, headers=H(PEOPLE))
    assert changed.status_code == 200, changed.text
    assert changed.json()["status"] == "draft_pending_approval"
    assert changed.json()["overrides"][-1]["note"] == "Starts in London"

    approved = client.post(f"/api/admin/starter-kits/{kit_id}/approve", headers=H(PEOPLE))
    assert approved.status_code == 200 and approved.json()["status"] == "placed"


def test_there_is_no_decline_for_a_starter_kit(client, db):
    assert onboard(client).status_code == 200
    (kit,) = _kits(client)
    assert client.post(f"/api/admin/starter-kits/{kit['id']}/decline", headers=H(PEOPLE)).status_code in (404, 405)


def test_tasks_are_listed_and_checked_off_by_the_people_team_only(client, db):
    assert onboard(client).status_code == 200
    (kit,) = _kits(client)
    assert client.post(f"/api/admin/starter-kits/{kit['id']}/approve", headers=H(PEOPLE)).status_code == 200
    _people_only_get(client, "/api/admin/tasks?status=all")
    task = next(t for t in client.get("/api/admin/tasks?status=all", headers=H(PEOPLE)).json() if t["status"] == "open")
    assert client.post(f"/api/admin/tasks/{task['id']}/check-off", headers=H(MANAGER)).status_code == 403
    assert client.post(f"/api/admin/tasks/{task['id']}/check-off", headers=H(MEMBER)).status_code == 403
    done = client.post(f"/api/admin/tasks/{task['id']}/check-off", headers=H(PEOPLE))
    assert done.status_code == 200 and done.json()["status"] == "done"


# ---- People team: sizes import, employees, reconciliation ----------------------------------------


def test_the_sizes_import_page_posts_the_sheet_for_the_people_team_only(client):
    for email in (MEMBER, MANAGER):
        response = client.post("/api/admin/sizes/import", content=SHEET, headers={**H(email), **SHEET_HEADERS})
        assert response.status_code == 403
    response = client.post(
        "/api/admin/sizes/import?source_name=bundled%20sample%20sheet",
        content=SHEET,
        headers={**H(PEOPLE), **SHEET_HEADERS},
    )
    assert response.status_code == 200 and response.json()["rows"] == 12


def test_the_employee_list_is_for_the_people_team_only(client):
    _import_sheet(client)
    _people_only_get(client, "/api/admin/employees")
    rows = client.get("/api/admin/employees", headers=H(PEOPLE)).json()
    assert len(rows) == 12 and all("name" in r for r in rows)


def test_reconciliation_is_listed_and_decided_by_the_people_team_only(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-WHT-M", 2)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER)).json()
    hook = "/api/webhooks/warehouse"
    secret = {"X-Warehouse-Secret": TEST_SECRET}
    first = {"type": "tracking", "order_ref": order["ref"], "tracking_number": "1Z-SCREEN-OLD", "carrier": "Sample carrier", "event_id": "evt-screen-1"}
    second = dict(first, tracking_number="1Z-SCREEN-NEW", event_id="evt-screen-2")
    assert client.post(hook, json=first, headers=secret).status_code == 200
    assert client.post(hook, json=second, headers=secret).status_code == 200

    _people_only_get(client, "/api/admin/reconciliations?status=open")
    (item,) = client.get("/api/admin/reconciliations?status=open", headers=H(PEOPLE)).json()
    assert item["kind"] == "tracking_replaced" and item["status"] == "open"

    decide = f"/api/admin/reconciliations/{item['id']}/decide"
    for email in (MEMBER, MANAGER):
        assert client.post(decide, json={"decision": "approve"}, headers=H(email)).status_code == 403
    declined = client.post(decide, json={"decision": "decline", "note": "Wrong number"}, headers=H(PEOPLE))
    assert declined.status_code == 200 and declined.json()["status"] == "declined"


def test_a_conflicting_warehouse_event_cannot_be_approved_from_the_page(client, db):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-WHT-M", 2)])
    client.post("/api/orders", json=order_body(cart_id), headers=H(MEMBER))
    hook = "/api/webhooks/warehouse"
    secret = {"X-Warehouse-Secret": TEST_SECRET}
    stock = {"type": "stock", "event_id": "evt-screen-stock", "sku": "CG-HOOD-BLK-XL", "on_hand": 5, "lead_time_days": 0}
    assert client.post(hook, json=stock, headers=secret).status_code == 200
    assert client.post(hook, json=dict(stock, on_hand=6), headers=secret).status_code == 409
    (item,) = client.get("/api/admin/reconciliations?status=open", headers=H(PEOPLE)).json()
    assert item["kind"] == "event_conflict"
    refused = client.post(f"/api/admin/reconciliations/{item['id']}/decide", json={"decision": "approve"}, headers=H(PEOPLE))
    assert refused.status_code == 409
