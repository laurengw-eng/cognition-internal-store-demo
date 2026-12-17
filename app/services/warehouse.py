"""Warehouse interface: stock in, demand out, lead times.

STUB: there is no real warehouse API. `StubWarehouseClient` answers from memory and
keeps pushed demand in a list. Replace it with a class that calls the vendor's API and
the rest of the code stays the same. The interface is `WarehouseClient` below.

Demand flows one way, from merch orders to the warehouse (first-principles.md section 9).
The vendor's stock count is the truth for availability; our demand numbers are a
forecast for the vendor.

Run by hand (no scheduler in this build):
    python -m app.services.warehouse
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import Settings, load_settings
from app.constants import CHANNEL_WAREHOUSE, FULFIL_ON_SITE, LIVE_ORDER_STATUSES
from app.db import make_engine, make_session_factory, utcnow
from app.models import Order, OrderLine, OutboxMessage, Variant
from app.services import outbox
from app.services.tracking import apply_stock_update

log = logging.getLogger("merch.warehouse")


class WarehouseClient(Protocol):
    def lead_time_days(self, sku: str) -> int | None:
        """Estimated lead time for an out-of-stock SKU, in days."""

    def push_demand(self, snapshot: dict[str, Any]) -> str:
        """Send the demand snapshot. Returns a receipt id."""

    def poll_stock(self) -> list[dict[str, Any]]:
        """Stock updates since the last poll: [{sku, on_hand, lead_time_days?}]."""


# STUB: the warehouse's answer for restock lead times, in days. Only the stub API holds these; the kit
# path asks the API at decision time and never reads a figure stored in the database (owner's answer 2,
# 17 Dec 2026). A SKU not listed is in stock and needs no restock, so the API answers 0.
STUB_LEAD_TIMES = {"CG-HOOD-BLK-XL": 21, "CG-HOOD-GRY-XL": 21}


class StubWarehouseClient:
    """STUB of the warehouse API. No network calls are made.

    `unknown` lists SKUs the API has no figure for. For those, lead_time_days returns None, which means
    the item cannot be approved for a ship-by kit (services/onboarding.py).
    """

    def __init__(
        self,
        lead_times: dict[str, int] | None = None,
        pending_updates: list[dict[str, Any]] | None = None,
        unknown: set[str] | None = None,
    ):
        self._lead_times = dict(lead_times or {})
        self._pending = list(pending_updates or [])
        self._unknown = set(unknown or ())
        self.pushed: list[dict[str, Any]] = []

    def lead_time_days(self, sku: str) -> int | None:
        if sku in self._unknown:
            return None
        return self._lead_times.get(sku, 0)

    def push_demand(self, snapshot: dict[str, Any]) -> str:
        self.pushed.append(snapshot)
        return f"stub-receipt-{len(self.pushed)}"

    def poll_stock(self) -> list[dict[str, Any]]:
        updates, self._pending = self._pending, []
        return updates


def refresh_lead_times(session: Session, client: WarehouseClient) -> int:
    count = 0
    for variant in session.scalars(select(Variant)):
        variant.lead_time_days = client.lead_time_days(variant.sku) or 0
        count += 1
    session.commit()
    return count


def demand_snapshot(session: Session, *, now: datetime, window_days: int) -> dict[str, Any]:
    """Live order demand by SKU, sender's office and sender's team over the window. On-site kits are left out."""
    start = now - timedelta(days=window_days)
    rows = session.execute(
        select(Variant.sku, Order.sender_office, Order.sender_team, OrderLine.quantity)
        .join(OrderLine, OrderLine.variant_id == Variant.id)
        .join(Order, Order.id == OrderLine.order_id)
        .where(
            Order.status.in_(LIVE_ORDER_STATUSES),
            Order.placed_at >= start,
            or_(Order.fulfilment.is_(None), Order.fulfilment != FULFIL_ON_SITE),  # on-site kits never leave the office
        )
    ).all()
    totals: dict[tuple[str, str, str], int] = {}
    for sku, office, team, qty in rows:
        key = (sku, office or "no office", team)
        totals[key] = totals.get(key, 0) + qty
    return {
        "generated_at": now.isoformat(),
        "window_days": window_days,
        "demand": [
            {"sku": sku, "office": office, "team": team, "quantity": qty}
            for (sku, office, team), qty in sorted(totals.items())
        ],
    }


def sync_demand(session: Session, client: WarehouseClient, *, settings: Settings, now: datetime | None = None) -> OutboxMessage:
    now = now or utcnow()
    snapshot = demand_snapshot(session, now=now, window_days=settings.demand_window_days)
    receipt = client.push_demand(snapshot)
    message, _ = outbox.enqueue(
        session,
        channel=CHANNEL_WAREHOUSE,
        kind="warehouse_demand",
        recipient="warehouse-stub",
        subject=f"Demand snapshot {snapshot['generated_at']}",
        body=json.dumps({"receipt": receipt, **snapshot}, sort_keys=True),
        dedupe_key=f"warehouse_demand:{snapshot['generated_at']}",
    )
    session.commit()
    return message


def poll_stock(session: Session, client: WarehouseClient) -> int:
    applied = 0
    for update in client.poll_stock():
        apply_stock_update(
            session,
            sku=update["sku"],
            on_hand=int(update["on_hand"]),
            lead_time_days=update.get("lead_time_days"),
            source="poll",
        )
        applied += 1
    return applied


def main() -> None:  # pragma: no cover - manual entry point
    logging.basicConfig(level=logging.INFO)
    settings = load_settings()
    engine = make_engine(settings.database_url)
    factory = make_session_factory(engine)
    client = StubWarehouseClient()
    with factory() as session:
        lead = refresh_lead_times(session, client)
        applied = poll_stock(session, client)
        message = sync_demand(session, client, settings=settings)
    print(f"lead times refreshed: {lead}; stock updates applied: {applied}; demand recorded: outbox #{message.id}")


if __name__ == "__main__":  # pragma: no cover
    main()
