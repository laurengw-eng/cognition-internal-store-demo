"""Budget ledger: the record of what each order cost its team, in integer cents.

Rules (DECISIONS.md, 'Added 17 Dec 2026'):
  - A non-flagged order writes one charge per order line, at the line's unit cost times its quantity.
  - A flagged order writes its charges only when the People team approves it.
  - Cancelling an order writes a reversal for each of its charges: the same amount, negated.
  - Every entry has an idempotency_key, unique in the table. Writing the same entry twice is a no-op,
    so a repeated cancel cannot reverse a charge twice.

Spend is computed from these entries (services/kpis.py), not from the orders.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import LEDGER_CHARGE, LEDGER_REVERSAL
from app.models import LedgerEntry, Order


def _post(
    session: Session,
    *,
    order: Order,
    amount: int,
    kind: str,
    key: str,
    team: str,
    office: str | None,
    now: datetime,
) -> LedgerEntry:
    existing = session.scalar(select(LedgerEntry).where(LedgerEntry.idempotency_key == key))
    if existing is not None:
        return existing
    entry = LedgerEntry(
        team=team,
        office=office,
        order_id=order.id,
        amount=amount,
        kind=kind,
        created_at=now,
        idempotency_key=key,
    )
    session.add(entry)
    session.flush()
    return entry


def write_charges(session: Session, order: Order, *, now: datetime) -> list[LedgerEntry]:
    """One charge per order line: unit cost times quantity, as it stood when the order was placed."""
    session.flush()  # give the lines their ids, which the keys use
    return [
        _post(
            session,
            order=order,
            amount=line.unit_cost_cents * line.quantity,
            kind=LEDGER_CHARGE,
            key=f"charge:{order.id}:{line.id}",
            team=order.sender_team,
            office=order.sender_office,
            now=now,
        )
        for line in order.lines
    ]


def reverse_charges(session: Session, order: Order, *, now: datetime) -> list[LedgerEntry]:
    """Equal and opposite reversal for each charge on the order. Reversing again writes nothing new."""
    charges = session.scalars(
        select(LedgerEntry).where(LedgerEntry.order_id == order.id, LedgerEntry.kind == LEDGER_CHARGE)
    ).all()
    return [
        _post(
            session,
            order=order,
            amount=-charge.amount,
            kind=LEDGER_REVERSAL,
            key=f"reversal:{charge.idempotency_key}",
            team=charge.team,
            office=charge.office,
            now=now,
        )
        for charge in charges
    ]
