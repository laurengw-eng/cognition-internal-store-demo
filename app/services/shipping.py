"""Shipping schedule and cancel cut-off, both derived from the date needed or the start date.

Owner's decisions (17 Dec 2026, first-principles.md sections 22 and 24):
  - The ship window is processing + restock lead time + transit + buffer, in business days. The restock
    lead time is ADDED to transit, not compared with it (section 24, item 3).
  - Processing 1 business day, transit 5 (UPS Ground's outer bound domestically; Worldwide Expedited's outer
    bound internationally), buffer 1 day. Business days skip weekends and public holidays of the origin and
    the destination (business_days.py).
  - The restock lead time is the warehouse API's figure, kept as given. It is 0 when the item is in stock.
    A kit waits for its slowest item, so its restock is the longest of its items' figures.

The breakdown returned by the API has these keys: processing_days, restock_days, transit_days, buffer_days,
total_business_days.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from app.config import Settings
from app.services.business_days import add_business_days, subtract_business_days


def restock_days(lead_times_days: list[int]) -> int:
    """The restock time for an order of several items: the slowest item's. 0 when nothing needs restocking."""
    return max(lead_times_days) if lead_times_days else 0


def ship_window_breakdown(settings: Settings, restock: int = 0) -> dict[str, int]:
    """Each part of the window, and its total, in business days. The shape the API returns."""
    return {
        "processing_days": settings.processing_days,
        "restock_days": restock,
        "transit_days": settings.transit_days,
        "buffer_days": settings.shipping_buffer_days,
        "total_business_days": settings.processing_days + restock + settings.transit_days + settings.shipping_buffer_days,
    }


def ship_window_days(settings: Settings, restock: int = 0) -> int:
    """Business days from ship-by to the start or needed date: processing, restock, transit, then the buffer."""
    return ship_window_breakdown(settings, restock)["total_business_days"]


def earliest_date_needed(today: date, settings: Settings, countries: tuple[str, ...]) -> date:
    """Shortest allowed lead time for a standard order. Standard orders are placed only for items in stock, so restock is 0."""
    return add_business_days(today, ship_window_days(settings), countries)


def ship_by_for(date_needed: date, settings: Settings, countries: tuple[str, ...]) -> date:
    return subtract_business_days(date_needed, ship_window_days(settings), countries)


def cancel_cutoff_for(ship_by: date) -> datetime:
    """Cancellable up to the start of the day before shipping is scheduled. To confirm."""
    return datetime.combine(ship_by - timedelta(days=1), time.min)


def kit_ship_by(start_date: date, lead_times_days: list[int], settings: Settings, countries: tuple[str, ...]) -> date:
    """Latest ship date for a starter kit: the start date, back over the kit's window in business days."""
    return subtract_business_days(start_date, ship_window_days(settings, restock_days(lead_times_days)), countries)


def kit_ship_window(settings: Settings, lead_times_days: list[int]) -> dict[str, Any]:
    """The breakdown for a kit, from its items' restock figures."""
    return ship_window_breakdown(settings, restock_days(lead_times_days))
