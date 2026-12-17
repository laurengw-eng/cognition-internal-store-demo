"""Business days and public holidays, for ship-by and earliest-date arithmetic.

Owner's answer (17 Dec 2026): count business days, and count public holidays for the origin AND the
destination country. A day is a business day when it is Monday to Friday and is not a public holiday in
either country. Holidays come from the `holidays` package (pinned in requirements.txt).
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import holidays


def normalise_country(code: str) -> str:
    return code.strip().upper()


def is_supported_country(code: str) -> bool:
    try:
        holidays.country_holidays(normalise_country(code), years=2027)
    except NotImplementedError:
        return False
    return True


@lru_cache(maxsize=None)
def _calendar(country: str, year: int) -> holidays.HolidayBase:
    return holidays.country_holidays(country, years=year)


def countries_for(origin: str, destination: str) -> tuple[str, ...]:
    """The countries whose holidays count: the origin, and the destination if it is another country."""
    return tuple(dict.fromkeys([normalise_country(origin), normalise_country(destination)]))


def is_public_holiday(day: date, countries: tuple[str, ...]) -> bool:
    return any(day in _calendar(country, day.year) for country in countries)


def is_business_day(day: date, countries: tuple[str, ...]) -> bool:
    return day.weekday() < 5 and not is_public_holiday(day, countries)


def add_business_days(start: date, count: int, countries: tuple[str, ...]) -> date:
    """The count-th business day after `start`."""
    day, left = start, count
    while left > 0:
        day += timedelta(days=1)
        if is_business_day(day, countries):
            left -= 1
    return day


def subtract_business_days(start: date, count: int, countries: tuple[str, ...]) -> date:
    """The count-th business day before `start`. `start` itself is not counted."""
    day, left = start, count
    while left > 0:
        day -= timedelta(days=1)
        if is_business_day(day, countries):
            left -= 1
    return day
