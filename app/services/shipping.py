"""Shipping schedule and cancel cut-off, both derived from the date needed or the start date.

Owner's answer (17 Dec 2026): processing 1 business day, transit 5 business days (UPS Ground's outer
bound domestically; Worldwide Expedited's outer bound internationally), plus a 1-day buffer. Business
days skip weekends and public holidays in the origin and destination countries (business_days.py).

The restock lead time for a kit comes from the warehouse API, not from a stored figure. A SKU with no
lead time of its own (0) uses the transit days, so the longer of the two sets the window.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from app.config import Settings
from app.services.business_days import add_business_days, subtract_business_days


def ship_window_days(settings: Settings, longest_restock_lead_days: int = 0) -> int:
    """Business days from ship-by to the start or needed date: processing, then the longer of restock lead and transit, then the buffer."""
    return settings.processing_days + max(longest_restock_lead_days, settings.transit_days) + settings.shipping_buffer_days


def earliest_date_needed(today: date, settings: Settings, countries: tuple[str, ...]) -> date:
    """Shortest allowed lead time for a standard order."""
    return add_business_days(today, ship_window_days(settings), countries)


def ship_by_for(date_needed: date, settings: Settings, countries: tuple[str, ...]) -> date:
    return subtract_business_days(date_needed, ship_window_days(settings), countries)


def cancel_cutoff_for(ship_by: date) -> datetime:
    """Cancellable up to the start of the day before shipping is scheduled. To confirm."""
    return datetime.combine(ship_by - timedelta(days=1), time.min)


def kit_ship_by(start_date: date, lead_times_days: list[int], settings: Settings, countries: tuple[str, ...]) -> date:
    """Latest ship date for a starter kit: the start date, back over the kit's window in business days."""
    longest = max(lead_times_days) if lead_times_days else 0
    return subtract_business_days(start_date, ship_window_days(settings, longest), countries)
