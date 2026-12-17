"""Sizes sheet import, and who sees what (DECISIONS.md, 'Added 17 Dec 2026 (onboarding)', roles).

People team: every row, the import, the onboarding list and check-offs.
Manager: headcount and counts by size for their own team, never names.
Member: their own sizes only.
"""

from __future__ import annotations

from sqlalchemy import func, select

from app.constants import ORDER_DECLINED
from app.db import utcnow
from app.models import Employee, Order
from seed import SIZES_SHEET_PATH
from tests.support import MANAGER, MEMBER, PEOPLE, H, onboard

SHEET = SIZES_SHEET_PATH.read_bytes()
HEADER = "employee_id,name,office,team,role,t_shirt_size,hoodie_size,consent,updated_on"


def _post_sheet(client, raw: bytes, email: str = PEOPLE):
    return client.post(
        "/api/admin/sizes/import",
        content=raw,
        headers={**H(email), "Content-Type": "text/csv"},
    )


# ---- the sizes sheet import ---------------------------------------------------------------


def test_the_sheet_imports_through_the_endpoint(client, db):
    response = _post_sheet(client, SHEET)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] is True
    assert body["rows"] == 12
    assert body["added"] == 12
    assert db.scalar(select(func.count(Employee.id))) == 12


def test_consent_off_in_the_sheet_stores_no_sizes(client, db):
    response = _post_sheet(client, SHEET)
    assert response.json()["sizes_withheld"] == 2  # E-1004 and E-2003 have consent false and sizes in the file
    row = db.scalar(select(Employee).where(Employee.employee_id == "E-1004"))
    assert row.consent is False
    assert row.t_shirt_size is None and row.hoodie_size is None


def test_a_missing_column_is_refused_and_named(client, db):
    raw = b"employee_id,name,office,team,role,t_shirt_size,hoodie_size,updated_on\nE-1,J,San Francisco,S,AE,M,M,2026-12-01\n"
    response = _post_sheet(client, raw)
    assert response.status_code == 422
    assert "consent" in response.json()["message"]
    assert db.scalar(select(func.count(Employee.id))) == 0


def test_a_bad_consent_value_imports_nothing(client, db):
    raw = f"{HEADER}\nE-1,J Doe,San Francisco,Sales,AE,M,M,maybe,2026-12-01\n".encode()
    response = _post_sheet(client, raw)
    assert response.status_code == 422
    assert "consent" in response.json()["message"]
    assert db.scalar(select(func.count(Employee.id))) == 0


def test_an_empty_body_is_refused(client):
    assert _post_sheet(client, b"   \n").status_code == 422


def test_a_byte_order_mark_from_an_export_is_accepted(client, db):
    response = _post_sheet(client, "﻿".encode("utf-8") + SHEET)
    assert response.status_code == 200, response.text
    assert response.json()["rows"] == 12


def test_a_second_upload_of_the_same_file_changes_nothing(client, db):
    _post_sheet(client, SHEET)
    again = _post_sheet(client, SHEET)
    assert again.json()["created"] is False
    assert db.scalar(select(func.count(Employee.id))) == 12


def test_only_the_people_team_imports_the_sheet(client):
    assert _post_sheet(client, SHEET, MEMBER).status_code == 403
    assert _post_sheet(client, SHEET, MANAGER).status_code == 403


def test_a_sheet_that_withdraws_consent_declines_an_open_kit(client, db):
    today = utcnow().date().isoformat()
    onboard(client)  # SF starter with consent: an open draft kit
    assert db.scalar(select(Order.status).where(Order.kind == "starter_kit")) == "draft_pending_approval"
    raw = f"{HEADER}\nE-9001,Test Starter,San Francisco,Sales,AE,,,false,{today}\n".encode()
    response = _post_sheet(client, raw)
    assert response.status_code == 200, response.text
    assert response.json()["consent_withdrawn"] == ["E-9001"]
    assert db.scalar(select(Order.status).where(Order.kind == "starter_kit")) == ORDER_DECLINED


# ---- roles -----------------------------------------------------------------------------


def test_a_member_sees_only_their_own_sizes(client, db):
    onboard(client, email="member@example.com", employee_id="E-MEM", sizes={"t_shirt": "S", "hoodie": "M"})
    onboard(client, event_id="ev-other", employee_id="E-OTHER", email="other@example.com", sizes={"t_shirt": "XL", "hoodie": "XXL"})
    response = client.get("/api/me/sizes", headers=H(MEMBER))
    assert response.status_code == 200
    own = response.json()
    assert own == {"on_file": True, "consent": True, "t_shirt_size": "S", "hoodie_size": "M", "updated_on": utcnow().date().isoformat()}
    assert "XL" not in response.text and "XXL" not in response.text
    assert "E-OTHER" not in response.text


def test_a_member_with_no_row_sees_that_nothing_is_on_file(client):
    response = client.get("/api/me/sizes", headers=H(MEMBER))
    assert response.json()["on_file"] is False
    assert response.json()["t_shirt_size"] is None


def test_a_member_cannot_read_the_people_team_or_headcount_views(client, db):
    _post_sheet(client, SHEET)
    assert client.get("/api/admin/employees", headers=H(MEMBER)).status_code == 403
    assert client.get("/api/admin/headcount", headers=H(MEMBER)).status_code == 403


def test_a_manager_gets_counts_for_their_own_team_and_no_names(client, db):
    _post_sheet(client, SHEET)
    response = client.get("/api/admin/headcount", headers=H(MANAGER))
    assert response.status_code == 200
    teams = response.json()
    assert [t["team"] for t in teams] == ["Recruiting"]  # the manager's team only
    recruiting = teams[0]
    assert recruiting["headcount"] == 2 and recruiting["consented"] == 2
    assert recruiting["counts"]["T-shirt"]["S"] == 1 and recruiting["counts"]["T-shirt"]["L"] == 1
    text = response.text
    for forbidden in ("Jane", "John", "E-1002", "E-2002", "@", "name", "email", "employee_id"):
        assert forbidden not in text


def test_a_manager_cannot_read_rows_or_run_the_import_or_batch(client, db):
    _post_sheet(client, SHEET)
    assert client.get("/api/admin/employees", headers=H(MANAGER)).status_code == 403
    assert client.get("/api/admin/batch", params={"office": "San Francisco"}, headers=H(MANAGER)).status_code == 403


def test_the_people_team_sees_every_row_with_names_and_sizes(client, db):
    _post_sheet(client, SHEET)
    rows = client.get("/api/admin/employees", headers=H(PEOPLE)).json()
    assert len(rows) == 12
    first = next(r for r in rows if r["employee_id"] == "E-1001")
    assert first["name"] == "John Doe"
    assert (first["t_shirt_size"], first["hoodie_size"]) == ("M", "L")


def test_the_people_team_headcount_covers_every_team(client, db):
    _post_sheet(client, SHEET)
    teams = {t["team"]: t for t in client.get("/api/admin/headcount", headers=H(PEOPLE)).json()}
    assert {"Recruiting", "Marketing", "Engineering", "Sales", "People"} <= set(teams)
    assert sum(t["headcount"] for t in teams.values()) == 12


def test_a_later_sheet_that_leaves_someone_out_keeps_their_row_and_sizes(client, db):
    # Owner's answer 6 (17 Dec 2026): sizes are kept. A row missing from a later sheet is never deleted.
    _post_sheet(client, SHEET)
    later = f"{HEADER}\nE-1001,John Doe,San Francisco,Marketing,Designer,L,L,true,2026-12-16\n".encode()
    response = _post_sheet(client, later)
    assert response.status_code == 200, response.text
    assert response.json()["updated"] == 1
    assert db.scalar(select(func.count(Employee.id))) == 12
    left_out = db.scalar(select(Employee).where(Employee.employee_id == "E-1004"))
    assert left_out is not None and left_out.name == "Jane Doe II"
    assert db.scalar(select(Employee.t_shirt_size).where(Employee.employee_id == "E-1001")) == "L"
