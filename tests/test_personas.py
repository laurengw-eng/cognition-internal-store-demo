"""Persona audit: what each of the three personas can reach, checked against DECISIONS section 8 and README "Endpoints".

Personas, as the owner asked (18 Dec 2026):
- employee: a member of staff who orders merch (role "member").
- manager: a team manager (role "manager"; the team is Recruiting in the seed).
- people admin: the People team (role "people_team").

Each row says which personas may call an endpoint. A 403 means the role check refused the call. Anything
else (200, 201, 404, 409, 422) means the role check let the call through. The matrix is the expectation;
a failure means the code and the documents disagree, and the message says which way.
"""

from __future__ import annotations

import pytest

from tests.support import MANAGER, MEMBER, PEOPLE, H, make_cart, order_body

EMPLOYEE, MGR, ADMIN = MEMBER, MANAGER, PEOPLE
ALL = {"employee", "manager", "people"}
PEOPLE_ONLY = {"people"}
MANAGERS = {"manager", "people"}
EMAIL = {"employee": EMPLOYEE, "manager": MGR, "people": ADMIN}

# (method, path, allowed personas). {id} is a placeholder that the probe fills with 1 (a real id is not needed:
# the role check runs before the lookup, so a 404 means "allowed, nothing with that id").
MATRIX = [
    ("GET", "/api/products", ALL),
    ("GET", "/api/products/{id}", ALL),
    ("POST", "/api/cart", ALL),
    ("GET", "/api/cart/{id}", ALL),  # allowed for the owner; cross-user checked separately
    ("GET", "/api/cart/{id}/window", ALL),
    ("POST", "/api/orders", ALL),
    ("GET", "/api/orders", ALL),
    ("GET", "/api/orders/{id}", ALL),  # owner or People team; cross-user checked separately
    ("POST", "/api/orders/{id}/cancel", ALL),
    ("GET", "/api/me", ALL),
    ("GET", "/api/me/sizes", ALL),
    ("POST", "/api/help/messages", ALL),
    ("GET", "/api/gifting/bundles", ALL),
    ("POST", "/api/gifting/requests", ALL),
    ("GET", "/api/admin/kpis", MANAGERS),
    ("GET", "/api/admin/stock", MANAGERS),
    ("GET", "/api/admin/flags", MANAGERS),  # manager: own team, read-only
    ("GET", "/api/admin/headcount", MANAGERS),  # manager: own team, no names
    ("GET", "/api/admin/spend", PEOPLE_ONLY),
    ("GET", "/api/admin/spend/funding", PEOPLE_ONLY),
    ("POST", "/api/admin/flags/{id}/decide", PEOPLE_ONLY),
    ("GET", "/api/admin/batch", PEOPLE_ONLY),
    ("GET", "/api/admin/employees", PEOPLE_ONLY),
    ("GET", "/api/admin/orders", PEOPLE_ONLY),  # every order with who placed it; managers see counts only
    ("POST", "/api/admin/sizes/import", PEOPLE_ONLY),
    ("GET", "/api/admin/onboarding", PEOPLE_ONLY),
    ("POST", "/api/admin/onboarding/{id}/check-off", PEOPLE_ONLY),
    ("GET", "/api/admin/tasks", PEOPLE_ONLY),
    ("POST", "/api/admin/tasks/{id}/check-off", PEOPLE_ONLY),
    ("POST", "/api/admin/starter-kits/{id}/approve", PEOPLE_ONLY),
    ("POST", "/api/admin/starter-kits/{id}/override", PEOPLE_ONLY),
    ("GET", "/api/admin/reconciliations", PEOPLE_ONLY),  # TO CONFIRM in DECISIONS: not written down for managers
    ("POST", "/api/admin/reconciliations/{id}/decide", PEOPLE_ONLY),
]

BODY = {
    "POST /api/cart": {"lines": []},
    "POST /api/orders": {},
    "POST /api/help/messages": {"text": "hello"},
    "POST /api/gifting/requests": {},
    "POST /api/admin/flags/{id}/decide": {"decision": "approve", "note": "x"},
    "POST /api/admin/starter-kits/{id}/override": {"note": "x"},
    "POST /api/admin/sizes/import": {"csv": ""},
}


def _fill(path: str) -> str:
    return path.replace("{id}", "1")


def _status(client, method: str, path: str, email: str) -> int:
    body = BODY.get(f"{method} {path}")
    response = client.request(method, _fill(path), json=body, headers=H(email))
    return response.status_code


def _denied(code: int) -> bool:
    return code in (401, 403)


@pytest.mark.parametrize("method,path,allowed", MATRIX, ids=[f"{m} {p}" for m, p, _ in MATRIX])
def test_each_persona_reaches_only_what_the_documents_allow(client, method, path, allowed):
    problems = []
    for persona, email in EMAIL.items():
        code = _status(client, method, path, email)
        if persona in allowed and _denied(code):
            problems.append(f"{persona} is refused ({code}) but the documents allow it")
        if persona not in allowed and not _denied(code):
            problems.append(f"{persona} gets through ({code}) but the documents do not allow it")
    assert not problems, f"{method} {path}: " + "; ".join(problems)


def test_members_never_see_unit_cost(client):
    product = client.get("/api/products", headers=H(EMPLOYEE)).json()[0]
    detail = client.get(f"/api/products/{product['id']}", headers=H(EMPLOYEE)).json()
    assert "unit_cost_cents" not in str(detail)


def test_managers_never_see_unit_cost(client):
    product = client.get("/api/products", headers=H(MGR)).json()[0]
    detail = client.get(f"/api/products/{product['id']}", headers=H(MGR)).json()
    assert "unit_cost_cents" not in str(detail)


def test_headcount_shows_no_names_or_emails_to_a_manager(client):
    body = client.get("/api/admin/headcount", headers=H(MGR))
    assert body.status_code == 200, body.text
    text = body.text.lower()
    assert "@" not in text
    assert "name" not in text


def test_a_member_cannot_read_another_members_cart(client):
    cart_id = make_cart(client, EMPLOYEE, [("CG-TEE-BLK-M", 1)])
    assert _denied(client.get(f"/api/cart/{cart_id}", headers=H(MGR)).status_code) or client.get(
        f"/api/cart/{cart_id}", headers=H(MGR)
    ).status_code == 404


def test_a_member_cannot_cancel_or_read_another_members_order(client):
    cart_id = make_cart(client, EMPLOYEE, [("CG-TEE-BLK-M", 1)])
    order = client.post("/api/orders", json=order_body(cart_id), headers=H(EMPLOYEE))
    if order.status_code not in (200, 201):
        pytest.skip("order not placed in this fixture: " + order.text[:120])
    order_id = order.json()["id"]
    assert client.get(f"/api/orders/{order_id}", headers=H(MGR)).status_code in (403, 404)
    assert client.post(f"/api/orders/{order_id}/cancel", headers=H(MGR)).status_code in (403, 404)


def test_the_decline_route_is_gone(client):
    """The People team cannot decline a kit (DECISIONS owner decision 2): the decline endpoint was removed."""
    code = client.post("/api/admin/starter-kits/1/decline", json={"note": "x"}, headers=H(ADMIN)).status_code
    assert code in (404, 405)


def test_all_orders_is_only_for_the_people_team(client):
    """Orders list with all=true: only the People team sees everyone's orders."""
    cart_id = make_cart(client, EMPLOYEE, [("CG-TEE-BLK-M", 1)])
    client.post("/api/orders", json=order_body(cart_id), headers=H(EMPLOYEE))
    for persona, email in (("employee", EMPLOYEE), ("manager", MGR)):
        listed = client.get("/api/orders?all=true", headers=H(email))
        if listed.status_code == 200:
            owners = {(o.get("sender") or {}).get("email") for o in listed.json()}
            assert owners <= {email}, f"{persona} sees other people's orders with all=true: {owners}"


def test_managers_kpis_have_no_spend_change(client):
    """FP section 7: the spend change is for the People team only."""
    body = client.get("/api/admin/kpis", headers=H(MGR))
    assert body.status_code == 200, body.text
    assert body.json()["month_over_month_spend_increase_pct"] is None  # the key stays, the value is hidden


def test_managers_stock_board_has_no_unit_cost(client):
    body = client.get("/api/admin/stock", headers=H(MGR))
    assert body.status_code == 200, body.text
    assert "unit_cost" not in body.text


def test_managers_flags_are_read_only_and_own_team(client):
    """DECISIONS section 8: managers see flags for their own team, read-only."""
    body = client.get("/api/admin/flags", headers=H(MGR))
    assert body.status_code == 200, body.text
    teams = {(f.get("context") or {}).get("sender_team") for f in body.json()}
    assert teams <= {"Recruiting"}, f"manager sees other teams' flags: {teams}"
    assert client.post("/api/admin/flags/1/decide", json={"decision": "approve", "note": "x"}, headers=H(MGR)).status_code == 403
