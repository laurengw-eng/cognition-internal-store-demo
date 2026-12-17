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
