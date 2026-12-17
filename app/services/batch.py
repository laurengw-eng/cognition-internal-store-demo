"""Office batch and team headcount, both read from the employees table.

first-principles.md section 8: the office batch pre-fills each item's count by size from the sizes
sheet and the onboarding webhook, and shows when its headcount was last confirmed. Sizes count only
for employees who consented (DECISIONS.md, onboarding). The headcount view gives managers counts by
size for their own team, with no names.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.constants import APPAREL_SIZES, SIZED_ITEMS
from app.errors import ApiError
from app.models import Employee, Office, SizeImport


def _empty_counts() -> dict[str, dict[str, int]]:
    return {item: {size: 0 for size in APPAREL_SIZES} for item, _ in SIZED_ITEMS}


def _count_sizes(employees: list[Employee]) -> dict[str, dict[str, int]]:
    """Counts by item and size. Only consented employees with a size are counted."""
    counts = _empty_counts()
    for employee in employees:
        if not employee.consent:
            continue
        for item, field_name in SIZED_ITEMS:
            size = getattr(employee, field_name)
            if size in APPAREL_SIZES:
                counts[item][size] += 1
    return counts


def _items(counts: dict[str, dict[str, int]]) -> list[dict[str, Any]]:
    return [{"item": item, "counts": counts[item], "total": sum(counts[item].values())} for item, _ in SIZED_ITEMS]


def _source(session: Session) -> dict[str, Any] | None:
    latest = session.scalar(select(SizeImport).order_by(SizeImport.imported_at.desc(), SizeImport.id.desc()).limit(1))
    if latest is None:
        return None
    return {
        "import_id": latest.id,
        "sha256": latest.sha256,
        "source_name": latest.source_name,
        "imported_at": latest.imported_at.isoformat(),
    }


def build_office_batch(session: Session, *, office_name: str, now: datetime, stale_days: int) -> dict[str, Any]:
    """Pre-filled counts for one office, with the headcount date, a stale flag and totals."""
    office = session.scalar(select(Office).where(func.lower(Office.name) == office_name.strip().lower()))
    if office is None:
        raise ApiError(404, {"message": f"Unknown office: {office_name}"})

    employees = list(session.scalars(select(Employee).where(Employee.office_id == office.id)))
    base: dict[str, Any] = {
        "office": office.name,
        "source": _source(session),
        "headcount": {"employees": len(employees), "consented": sum(1 for e in employees if e.consent)},
    }
    if not employees:
        return {
            **base,
            "headcount_confirmed_on": None,
            "headcount_age_days": None,
            "stale": False,
            "stale_message": None,
            "items": [],
            "totals": {"counts": {size: 0 for size in APPAREL_SIZES}, "total": 0},
            "message": "No employees are recorded for this office yet.",
        }

    confirmed_on = max(e.updated_on for e in employees)
    age_days = (now.date() - confirmed_on).days
    stale = age_days > stale_days
    stale_message = None
    if stale:
        stale_message = (
            f"These numbers are based on {confirmed_on:%B %Y}. Since then, people have "
            "probably joined. Check the database for anyone missing."
        )
    counts = _count_sizes(employees)
    totals = {size: sum(counts[item][size] for item, _ in SIZED_ITEMS) for size in APPAREL_SIZES}
    return {
        **base,
        "headcount_confirmed_on": confirmed_on.isoformat(),
        "headcount_age_days": age_days,
        "stale": stale,
        "stale_message": stale_message,
        "items": _items(counts),
        "totals": {"counts": totals, "total": sum(totals.values())},
        "message": None,
    }


def build_headcount(session: Session, *, team: str | None) -> list[dict[str, Any]]:
    """Headcount and counts by size, one entry per team. No names, emails or ids.

    `team` limits the result to one team (managers). None returns every team (People team).
    """
    stmt = select(Employee).order_by(Employee.team, Employee.id)
    if team is not None:
        stmt = stmt.where(Employee.team == team)
    by_team: dict[str, list[Employee]] = {}
    for employee in session.scalars(stmt):
        by_team.setdefault(employee.team, []).append(employee)
    result = []
    for name, members in by_team.items():
        counts = _count_sizes(members)
        result.append(
            {
                "team": name,
                "headcount": len(members),
                "consented": sum(1 for e in members if e.consent),
                "counts": {item: counts[item] for item, _ in SIZED_ITEMS},
            }
        )
    return result
