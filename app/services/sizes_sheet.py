"""Sizes sheet importer: reads the People team's sizes sheet (CSV) into the employees table.

STUB: the real sheet is an Excel workbook. An Apps Script or Power Query export would POST its CSV
to this same endpoint (POST /api/admin/sizes/import). This module only reads the CSV text.

Columns: employee_id, name, office, team, role, t_shirt_size, hoodie_size, consent, updated_on.
  consent     true/false (also yes/no, 1/0). Sizes are kept only when consent is true.
  updated_on  the date the record was confirmed (YYYY-MM-DD). The office batch's headcount date.

Rules (DECISIONS.md, onboarding):
  - All rows are checked first. One bad row imports nothing.
  - A row whose updated_on is older than the stored record is skipped: the newer record wins.
  - consent false stores no sizes, and any sizes in the file for that row are withheld.
  - Importing a file whose SHA-256 is already recorded changes nothing.
"""

from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import APPAREL_SIZES
from app.models import Employee, Office, SizeImport
from app.services.onboarding import withdraw_consent

REQUIRED_COLUMNS = (
    "employee_id",
    "name",
    "office",
    "team",
    "role",
    "t_shirt_size",
    "hoodie_size",
    "consent",
    "updated_on",
)
TRUE_WORDS = {"true", "yes", "1"}
FALSE_WORDS = {"false", "no", "0"}


@dataclass
class ImportSummary:
    created: bool  # False when this exact file was imported before
    rows: int = 0
    added: int = 0
    updated: int = 0
    kept_newer: int = 0  # the stored record was newer than the row
    sizes_withheld: int = 0  # sizes in rows without consent, not stored
    consent_withdrawn: list[str] = field(default_factory=list)  # employee ids whose consent the file withdrew


class SheetError(ValueError):
    """The file cannot be imported. Nothing has been written."""


def _parse_consent(value: str, line_no: int, errors: list[str]) -> bool:
    word = value.strip().lower()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    errors.append(f"line {line_no}: consent {value!r} must be true or false")
    return False


def _parse_size(value: str, field_name: str, line_no: int, errors: list[str]) -> str | None:
    size = value.strip().upper()
    if not size:
        return None
    if size not in APPAREL_SIZES:
        errors.append(f"line {line_no}: {field_name} {value!r} is not one of {', '.join(APPAREL_SIZES)}")
        return None
    return size


def import_sizes_sheet(session: Session, *, raw: bytes, source_name: str, now: datetime) -> ImportSummary:
    """Import one sizes sheet. Raises SheetError with every problem found, before writing anything."""
    digest = hashlib.sha256(raw).hexdigest()
    if session.scalar(select(SizeImport.id).where(SizeImport.sha256 == digest)) is not None:
        return ImportSummary(created=False)

    text = raw.decode("utf-8-sig")  # sheet exports often start with a byte-order mark
    reader = csv.DictReader(io.StringIO(text))
    headers = {name.strip() for name in (reader.fieldnames or [])}
    missing = [name for name in REQUIRED_COLUMNS if name not in headers]
    if missing:
        raise SheetError(f"The sheet needs the columns: {', '.join(REQUIRED_COLUMNS)}. Missing: {', '.join(missing)}.")

    offices = {o.name.lower(): o for o in session.scalars(select(Office))}
    errors: list[str] = []
    seen: set[str] = set()
    parsed: list[dict] = []
    for line_no, record in enumerate(reader, start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in record.items()}
        employee_id = row.get("employee_id", "")
        if not employee_id:
            errors.append(f"line {line_no}: employee_id is empty")
        elif employee_id in seen:
            errors.append(f"line {line_no}: {employee_id} appears twice")
        seen.add(employee_id)
        if not row.get("name"):
            errors.append(f"line {line_no}: name is empty")
        office = offices.get(row.get("office", "").lower())
        if office is None:
            errors.append(f"line {line_no}: unknown office {row.get('office')!r}")
        try:
            updated_on = date.fromisoformat(row.get("updated_on", ""))
        except ValueError:
            errors.append(f"line {line_no}: updated_on {row.get('updated_on')!r} must be YYYY-MM-DD")
            updated_on = None
        consent = _parse_consent(row.get("consent", ""), line_no, errors)
        t_shirt = _parse_size(row.get("t_shirt_size", ""), "t_shirt_size", line_no, errors)
        hoodie = _parse_size(row.get("hoodie_size", ""), "hoodie_size", line_no, errors)
        parsed.append(
            {
                "employee_id": employee_id,
                "name": row.get("name", ""),
                "office": office,
                "team": row.get("team", ""),
                "job_role": row.get("role", ""),
                "consent": consent,
                "t_shirt": t_shirt,
                "hoodie": hoodie,
                "raw_sizes": bool(row.get("t_shirt_size") or row.get("hoodie_size")),
                "updated_on": updated_on,
            }
        )
    if not parsed:
        errors.append("the sheet has no rows under its header")
    if errors:
        raise SheetError("; ".join(errors[:20]) + (" (more not shown)" if len(errors) > 20 else ""))

    summary = ImportSummary(created=True, rows=len(parsed))
    existing = {e.employee_id: e for e in session.scalars(select(Employee))}
    for row in parsed:
        employee = existing.get(row["employee_id"])
        if employee is not None and employee.updated_on > row["updated_on"]:
            summary.kept_newer += 1
            continue
        if not row["consent"] and row["raw_sizes"]:
            summary.sizes_withheld += 1
        if employee is None:
            employee = Employee(employee_id=row["employee_id"], name=row["name"], office_id=row["office"].id, updated_on=row["updated_on"], last_source="sheet")
            session.add(employee)
            summary.added += 1
        else:
            summary.updated += 1
            if employee.consent and not row["consent"]:
                summary.consent_withdrawn.append(employee.employee_id)
        employee.name = row["name"]
        employee.office_id = row["office"].id
        employee.team = row["team"]
        employee.job_role = row["job_role"]
        employee.consent = row["consent"]
        employee.t_shirt_size = row["t_shirt"] if row["consent"] else None
        employee.hoodie_size = row["hoodie"] if row["consent"] else None
        employee.updated_on = row["updated_on"]
        employee.last_source = "sheet"
        session.flush()
        if not row["consent"]:
            withdraw_consent(session, employee, now=now)

    session.add(
        SizeImport(
            source_name=source_name,
            sha256=digest,
            row_count=len(parsed),
            headcount_confirmed_on=max(r["updated_on"] for r in parsed) if parsed else now.date(),
            imported_at=now,
        )
    )
    session.commit()
    return summary
