"""Office batch: pre-filled counts by item and size, from an imported sizes sheet.

first-principles.md section 8. The sizes are imported from a CSV export of the sheet
(the sheet itself stays with the People team; this build takes its export as a file).
Each import is recorded with its SHA-256, so every batch says which version it used.

CSV columns: person_ref, office, item, size
  person_ref  an opaque id from the HR export. Never a name.
  office      an office name, e.g. "San Francisco"
  item        an apparel product name, e.g. "Hoodie"
  size        XS, S, M, L, XL or XXL
The headcount date is given on import (--confirmed-on), not per row.
"""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.constants import APPAREL_SIZES
from app.errors import ApiError
from app.models import Office, Product, SizeImport, SizeRow

REQUIRED_COLUMNS = {"person_ref", "office", "item", "size"}


def import_sizes_csv(
    session: Session,
    *,
    text: str,
    source_name: str,
    headcount_confirmed_on: date,
    now: datetime,
) -> tuple[SizeImport, bool]:
    """Import a sizes CSV. All rows must be valid, or nothing is imported.

    Returns (import, created). Importing the same file twice returns the first import.
    """
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    existing = session.scalar(select(SizeImport).where(SizeImport.sha256 == digest))
    if existing is not None:
        return existing, False

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or not REQUIRED_COLUMNS <= {name.strip() for name in reader.fieldnames}:
        raise ValueError(f"CSV needs the columns: {', '.join(sorted(REQUIRED_COLUMNS))}")

    offices = {o.name.lower(): o for o in session.scalars(select(Office))}
    products = {p.name.lower(): p for p in session.scalars(select(Product).where(Product.size_kind == "apparel"))}
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    rows: list[SizeRow] = []
    for line_no, record in enumerate(reader, start=2):
        record = {k.strip(): (v or "").strip() for k, v in record.items() if k}
        person_ref = record.get("person_ref", "")
        office = offices.get(record.get("office", "").lower())
        product = products.get(record.get("item", "").lower())
        size = record.get("size", "").upper()
        if not person_ref:
            errors.append(f"line {line_no}: person_ref is empty")
        if office is None:
            errors.append(f"line {line_no}: unknown office {record.get('office')!r}")
        if product is None:
            errors.append(f"line {line_no}: {record.get('item')!r} is not an apparel item")
        if size not in APPAREL_SIZES:
            errors.append(f"line {line_no}: size {record.get('size')!r} is not one of {', '.join(APPAREL_SIZES)}")
        if person_ref and product is not None:
            key = (person_ref, product.name)
            if key in seen:
                errors.append(f"line {line_no}: {person_ref} already has a {product.name} row")
            seen.add(key)
        if office and product and size in APPAREL_SIZES and person_ref:
            rows.append(SizeRow(office_id=office.id, person_ref=person_ref, item=product.name, size=size))
    if errors:
        raise ValueError("; ".join(errors[:20]) + (" (more not shown)" if len(errors) > 20 else ""))

    size_import = SizeImport(
        source_name=source_name,
        sha256=digest,
        row_count=len(rows),
        headcount_confirmed_on=headcount_confirmed_on,
        imported_at=now,
        rows=rows,
    )
    session.add(size_import)
    session.commit()
    return size_import, True


def build_office_batch(session: Session, *, office_name: str, now: datetime, stale_days: int) -> dict[str, Any]:
    """Pre-filled counts for one office, with the headcount date, a stale flag and totals."""
    office = session.scalar(select(Office).where(func.lower(Office.name) == office_name.strip().lower()))
    if office is None:
        raise ApiError(404, {"message": f"Unknown office: {office_name}"})

    latest = session.scalar(
        select(SizeImport)
        .where(SizeImport.id.in_(select(SizeRow.import_id).where(SizeRow.office_id == office.id)))
        .order_by(SizeImport.imported_at.desc(), SizeImport.id.desc())
        .limit(1)
    )
    if latest is None:
        return {
            "office": office.name,
            "source": None,
            "headcount_confirmed_on": None,
            "stale": False,
            "stale_message": None,
            "items": [],
            "totals": {"counts": {size: 0 for size in APPAREL_SIZES}, "total": 0},
            "message": "No sizes have been imported for this office yet.",
        }

    rows = session.scalars(
        select(SizeRow).where(SizeRow.import_id == latest.id, SizeRow.office_id == office.id)
    ).all()
    per_item: dict[str, dict[str, int]] = {}
    for row in rows:
        counts = per_item.setdefault(row.item, {size: 0 for size in APPAREL_SIZES})
        counts[row.size] += 1

    items = []
    for name in sorted(per_item):
        counts = per_item[name]
        items.append({"item": name, "counts": counts, "total": sum(counts.values())})

    totals = {size: sum(item["counts"][size] for item in items) for size in APPAREL_SIZES}
    age_days = (now.date() - latest.headcount_confirmed_on).days
    stale = age_days > stale_days
    stale_message = None
    if stale:
        stale_message = (
            f"These numbers are based on {latest.headcount_confirmed_on:%B %Y}. Since then, people have "
            "probably joined. Check the database for anyone missing."
        )
    return {
        "office": office.name,
        "source": {
            "import_id": latest.id,
            "sha256": latest.sha256,
            "source_name": latest.source_name,
            "imported_at": latest.imported_at.isoformat(),
        },
        "headcount_confirmed_on": latest.headcount_confirmed_on.isoformat(),
        "headcount_age_days": age_days,
        "stale": stale,
        "stale_message": stale_message,
        "items": items,
        "totals": {"counts": totals, "total": sum(totals.values())},
        "message": None,
    }
