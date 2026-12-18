"""Helpers shared by the tests. Demo users, dates and request bodies."""

from __future__ import annotations

from datetime import timedelta

from app.db import utcnow

TEST_SECRET = "test-only-secret"
ONBOARDING_SECRET = "test-only-onboarding-secret"


def H(email: str) -> dict[str, str]:
    """Headers that sign in as a demo user."""
    return {"X-User-Email": email}


MEMBER = "member@example.com"
MANAGER = "manager@example.com"
PEOPLE = "people@example.com"

HOME_RECIPIENT = {
    "name": "Test Recipient",
    "address": "7 Test Lane, Oakland, CA 94601",
    "city": "Oakland",
    "location_type": "home",
    "contact": "recipient@example.com",
}

OFFICE_RECIPIENT = {
    "name": "Office reception",
    "address": "100 Placeholder Office Way, San Francisco, CA 94105",
    "city": "San Francisco",
    "location_type": "office",
    "contact": "people@example.com",
}


def days_from_now(days: int) -> str:
    return (utcnow() + timedelta(days=days)).date().isoformat()


def make_cart(client, email: str, lines: list[tuple[str, int]]) -> int:
    response = client.post(
        "/api/cart",
        json={"lines": [{"sku": sku, "quantity": qty} for sku, qty in lines]},
        headers=H(email),
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def order_body(cart_id: int, recipient: dict | None = None, **extra) -> dict:
    body = {
        "cart_id": cart_id,
        "recipient": recipient or HOME_RECIPIENT,
        "date_needed": days_from_now(30),
    }
    body.update(extra)
    return body


def onboarding_event(**overrides) -> dict:
    """A consented onboarding event for a San Francisco starter. Override any field."""
    body = {
        "event_id": "ev-onboard-1",
        "employee_id": "E-9001",
        "name": "Test Starter",
        "email": "starter@example.com",
        "office": "San Francisco",
        "home_office": "San Francisco",
        "start_date": "2027-01-11",
        "sizes": {"t_shirt": "M", "hoodie": "L"},
        "consent": True,
    }
    body.update(overrides)
    return body


def onboard(client, **overrides):
    """POST an onboarding event with the shared secret."""
    return client.post(
        "/api/webhooks/onboarding",
        json=onboarding_event(**overrides),
        headers={"X-Onboarding-Secret": ONBOARDING_SECRET},
    )
