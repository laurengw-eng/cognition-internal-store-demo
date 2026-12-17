"""Office batch and the sizes import, read from the employees table (first-principles.md section 8).

Rewritten on 17 Dec 2026 when the batch's source moved from the person_ref CSV to the employees table.
Each test keeps the rule it checked before; the figures follow the new sample sheet (data/sizes_sheet.csv),
which has T-shirt and Hoodie columns only, so Crew neck is no longer an item in the batch.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import func, select

from app.constants import APPAREL_SIZES
from app.models import Employee, SizeImport
from app.services.batch import build_office_batch
from app.services.sizes_sheet import SheetError, import_sizes_sheet
from seed import SIZES_SHEET_PATH, seed_sizes_sheet
from tests.support import MANAGER, MEMBER, PEOPLE, H

NOW = datetime(2026, 12, 17, 12, 0, 0)
SHEET = SIZES_SHEET_PATH.read_bytes()


def _load_sample(db):
    seed_sizes_sheet(db, NOW, SIZES_SHEET_PATH)


def test_batch_totals_add_up(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)

    assert {item["item"] for item in batch["items"]} == {"T-shirt", "Hoodie"}
    for item in batch["items"]:
        assert item["total"] == sum(item["counts"].values())
        assert set(item["counts"]) == set(APPAREL_SIZES)
    assert batch["totals"]["total"] == sum(item["total"] for item in batch["items"])
    for size in APPAREL_SIZES:
        assert batch["totals"]["counts"][size] == sum(item["counts"][size] for item in batch["items"])


def test_batch_counts_only_consented_sizes(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    tee = next(item for item in batch["items"] if item["item"] == "T-shirt")
    # Five consenting people in SF have a T-shirt size. E-1004 (no consent, XS) is not counted.
    assert tee["total"] == 5
    assert tee["counts"]["XS"] == 0
    assert batch["headcount"] == {"employees": 6, "consented": 5}


def test_sample_headcount_from_july_is_flagged_stale(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    assert batch["headcount_confirmed_on"] == "2026-07-14"
    assert batch["stale"] is True
    assert batch["stale_message"].startswith("These numbers are based on July 2026.")
    assert "Check the database for anyone missing." in batch["stale_message"]


def test_fresh_headcount_is_not_flagged(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="London", now=NOW, stale_days=30)  # dated 8 Dec, nine days old
    assert batch["headcount_confirmed_on"] == "2026-12-08"
    assert batch["stale"] is False
    assert batch["stale_message"] is None


def test_batch_records_which_import_it_came_from(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    stored = db.scalars(select(SizeImport)).one()
    assert batch["source"]["sha256"] == stored.sha256
    assert batch["source"]["import_id"] == stored.id


def test_same_file_twice_is_not_imported_twice(client, db):
    first = import_sizes_sheet(db, raw=SHEET, source_name="a.csv", now=NOW)
    second = import_sizes_sheet(db, raw=SHEET, source_name="a.csv", now=NOW)
    assert first.created is True and second.created is False
    assert db.scalar(select(func.count(SizeImport.id))) == 1
    assert db.scalar(select(func.count(Employee.id))) == 12


def test_a_bad_row_imports_nothing(client, db):
    text = (
        "employee_id,name,office,team,role,t_shirt_size,hoodie_size,consent,updated_on\n"
        "E-1,John Doe,San Francisco,Sales,AE,M,M,true,2026-12-01\n"
        "E-2,Jane Doe,San Francisco,Sales,AE,XXXL,M,true,2026-12-01\n"
    )
    with pytest.raises(SheetError) as failed:
        import_sizes_sheet(db, raw=text.encode(), source_name="bad.csv", now=NOW)
    assert "XXXL" in str(failed.value)
    assert db.scalars(select(SizeImport)).all() == []
    assert db.scalars(select(Employee)).all() == []


def test_duplicate_employee_in_one_file_is_refused(client, db):
    text = (
        "employee_id,name,office,team,role,t_shirt_size,hoodie_size,consent,updated_on\n"
        "E-1,John Doe,San Francisco,Sales,AE,M,M,true,2026-12-01\n"
        "E-1,John Doe,San Francisco,Sales,AE,L,L,true,2026-12-01\n"
    )
    with pytest.raises(SheetError, match="appears twice"):
        import_sizes_sheet(db, raw=text.encode(), source_name="dup.csv", now=NOW)


def test_office_with_no_employees_says_so(client, db):
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    assert batch["items"] == []
    assert batch["message"] == "No employees are recorded for this office yet."


def test_batch_endpoint_is_for_the_people_team_only(client, db):
    _load_sample(db)
    assert client.get("/api/admin/batch", params={"office": "San Francisco"}, headers=H(MEMBER)).status_code == 403
    assert client.get("/api/admin/batch", params={"office": "San Francisco"}, headers=H(MANAGER)).status_code == 403
    response = client.get("/api/admin/batch", params={"office": "San Francisco"}, headers=H(PEOPLE))
    assert response.status_code == 200
    assert response.json()["stale"] is True


def test_unknown_office_is_404(client, db):
    response = client.get("/api/admin/batch", params={"office": "Nowhere"}, headers=H(PEOPLE))
    assert response.status_code == 404


def test_newer_record_is_not_overwritten_by_an_older_sheet_row(client, db):
    _load_sample(db)
    # An onboarding event on 17 Dec has updated E-1001 since the July sheet.
    employee = db.scalar(select(Employee).where(Employee.employee_id == "E-1001"))
    employee.updated_on = NOW.date()
    employee.t_shirt_size = "XL"
    db.commit()
    text = SHEET.decode("utf-8").replace("E-1001,John Doe,San Francisco,Marketing,Designer,M,L,true,2026-07-14", "E-1001,John Doe,San Francisco,Marketing,Designer,S,L,true,2026-07-14")
    summary = import_sizes_sheet(db, raw=text.encode(), source_name="older.csv", now=NOW)
    assert summary.kept_newer == 1
    db.refresh(employee)
    assert employee.t_shirt_size == "XL"
