"""Business days and public holidays for ship-by and the earliest date (owner's answers 1 and 2, 17 Dec 2026).

Processing 1 business day, transit 5 (UPS), buffer 1. Holidays of the origin and the destination country count.
"""

from __future__ import annotations

from datetime import date

from app.services.business_days import add_business_days, countries_for, is_business_day, subtract_business_days
from tests.support import HOME_RECIPIENT, MEMBER, H, make_cart


def test_weekends_are_not_business_days():
    us = ("US",)
    assert is_business_day(date(2026, 12, 18), us) is True   # Friday
    assert is_business_day(date(2026, 12, 19), us) is False  # Saturday
    assert subtract_business_days(date(2026, 12, 21), 1, us) == date(2026, 12, 18)  # Monday back to Friday


def test_a_holiday_of_either_country_is_skipped():
    # Christmas Day 2026 is a Friday. Monday 28 Dec is the UK's observed Boxing Day.
    assert is_business_day(date(2026, 12, 25), ("US",)) is False
    assert is_business_day(date(2026, 12, 28), ("US",)) is True
    assert is_business_day(date(2026, 12, 28), ("US", "GB")) is False


def test_the_destination_country_adds_its_own_holidays():
    assert countries_for("US", "US") == ("US",)
    assert countries_for("US", "GB") == ("US", "GB")
    assert countries_for("US", "kr") == ("US", "KR")


def test_add_and_subtract_are_inverse_over_a_holiday_week():
    countries = ("US", "KR")
    forward = add_business_days(date(2026, 12, 17), 7, countries)
    assert subtract_business_days(forward, 7, countries) == date(2026, 12, 17)


def test_an_order_to_a_country_with_a_holiday_gets_an_earlier_ship_by(client, db):
    # Needed Mon 4 Jan 2027. Window 7 business days. US only: Tue 22 Dec. With the UK's Boxing Day skipped: Mon 21 Dec.
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    recipient = dict(HOME_RECIPIENT, country="GB")
    response = client.post("/api/orders", json={"cart_id": cart_id, "recipient": recipient, "date_needed": "2027-01-04"}, headers=H(MEMBER))
    assert response.status_code == 201, response.text
    assert response.json()["ship_by"] == "2026-12-21"

    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    response = client.post("/api/orders", json={"cart_id": cart_id, "recipient": HOME_RECIPIENT, "date_needed": "2027-01-04"}, headers=H(MEMBER))
    assert response.status_code == 201, response.text
    assert response.json()["ship_by"] == "2026-12-22"


def test_an_unknown_country_code_is_refused(client):
    cart_id = make_cart(client, MEMBER, [("CG-TEE-BLK-M", 1)])
    recipient = dict(HOME_RECIPIENT, country="XX")
    response = client.post("/api/orders", json={"cart_id": cart_id, "recipient": recipient, "date_needed": "2027-01-04"}, headers=H(MEMBER))
    assert response.status_code == 422
