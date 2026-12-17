"""Office batch: pre-filled counts, totals, the stale headcount flag, and CSV import rules."""

from __future__ import annotations

from datetime import date, datetime
import pytest
from sqlalchemy import select

from app.constants import APPAREL_SIZES
from app.models import SizeImport, SizeRow
from app.services.batch import build_office_batch, import_sizes_csv
from seed import SAMPLE_SIZES_PATH, seed_sample_sizes
from tests.support import MANAGER, MEMBER, PEOPLE, H

NOW = datetime(2026, 12, 17, 12, 0, 0)


def _load_sample(db):
    seed_sample_sizes(db, NOW, SAMPLE_SIZES_PATH)


def test_batch_totals_add_up(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)

    assert {item["item"] for item in batch["items"]} == {"T-shirt", "Hoodie", "Crew neck"}
    for item in batch["items"]:
        assert item["total"] == sum(item["counts"].values())
        assert set(item["counts"]) == set(APPAREL_SIZES)
    assert batch["totals"]["total"] == sum(item["total"] for item in batch["items"])
    for size in APPAREL_SIZES:
        assert batch["totals"]["counts"][size] == sum(item["counts"][size] for item in batch["items"])


def test_sample_headcount_from_july_is_flagged_stale(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    assert batch["headcount_confirmed_on"] == "2026-07-14"
    assert batch["stale"] is True
    assert batch["stale_message"].startswith("These numbers are based on July 2026.")
    assert "Check the database for anyone missing." in batch["stale_message"]


def test_fresh_headcount_is_not_flagged(client, db):
    text = SAMPLE_SIZES_PATH.read_text(encoding="utf-8") + "\n"  # new bytes, so a new import
    import_sizes_csv(db, text=text, source_name="fresh.csv", headcount_confirmed_on=date(2026, 12, 15), now=NOW)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    assert batch["stale"] is False
    assert batch["stale_message"] is None


def test_batch_records_which_import_it_came_from(client, db):
    _load_sample(db)
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    stored = db.scalars(select(SizeImport)).one()
    assert batch["source"]["sha256"] == stored.sha256
    assert batch["source"]["import_id"] == stored.id


def test_same_file_twice_is_not_imported_twice(client, db):
    text = SAMPLE_SIZES_PATH.read_text(encoding="utf-8")
    first, created = import_sizes_csv(db, text=text, source_name="a.csv", headcount_confirmed_on=date(2026, 7, 14), now=NOW)
    second, created_again = import_sizes_csv(db, text=text, source_name="a.csv", headcount_confirmed_on=date(2026, 7, 14), now=NOW)
    assert created is True and created_again is False
    assert first.id == second.id


def test_a_bad_row_imports_nothing(client, db):
    text = "person_ref,office,item,size\nP-1,San Francisco,Tote bag,M\nP-2,San Francisco,Hoodie,XXXL\n"
    with pytest.raises(ValueError) as failed:
        import_sizes_csv(db, text=text, source_name="bad.csv", headcount_confirmed_on=date(2026, 7, 14), now=NOW)
    assert "not an apparel item" in str(failed.value)
    assert "XXXL" in str(failed.value)
    assert db.scalars(select(SizeImport)).all() == []
    assert db.scalars(select(SizeRow)).all() == []


def test_duplicate_person_and_item_in_one_file_is_refused(client, db):
    text = "person_ref,office,item,size\nP-1,San Francisco,Hoodie,M\nP-1,San Francisco,Hoodie,L\n"
    with pytest.raises(ValueError, match="already has a Hoodie row"):
        import_sizes_csv(db, text=text, source_name="dup.csv", headcount_confirmed_on=date(2026, 7, 14), now=NOW)


def test_office_with_no_sizes_says_so(client, db):
    batch = build_office_batch(db, office_name="San Francisco", now=NOW, stale_days=30)
    assert batch["items"] == []
    assert batch["message"] == "No sizes have been imported for this office yet."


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
