"""Shipping schedule and cancel cut-off, both derived from the date needed.

The orderer never picks a ship date (first-principles.md section 10, step 4). The system
works backwards from the date needed by. The day counts are not in the source docs:
they come from settings and are listed as "to confirm" in DECISIONS.md.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from app.config import Settings


def earliest_date_needed(today: date, settings: Settings) -> date:
    """Shortest allowed lead time: processing plus transit, counted in calendar days."""
    return today + timedelta(days=settings.processing_days + settings.transit_days)


def ship_by_for(date_needed: date, settings: Settings) -> date:
    return date_needed - timedelta(days=settings.processing_days + settings.transit_days)


def cancel_cutoff_for(ship_by: date) -> datetime:
    """Cancellable up to the start of the day before shipping is scheduled. To confirm."""
    return datetime.combine(ship_by - timedelta(days=1), time.min)


def kit_ship_by(start_date: date, lead_times_days: list[int], settings: Settings) -> date:
    """Latest ship date for a starter kit: start date minus (processing + the longest lead time).

    Each SKU's lead time is the warehouse's estimate. A SKU with no lead time (0) uses the
    transit default, so an in-stock item still needs its transit days. The kit ships as one
    parcel, so the longest of its lead times sets the date. DECISIONS.md, onboarding: TO CONFIRM.
    """
    per_sku = [days if days > 0 else settings.transit_days for days in lead_times_days]
    longest = max(per_sku) if per_sku else settings.transit_days
    return start_date - timedelta(days=settings.processing_days + longest)
