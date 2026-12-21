"""Request bodies (Pydantic v2). Responses are plain JSON built in views.py and the services,
because what a person may see depends on their role."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from app.services.business_days import is_supported_country


class CartLineIn(BaseModel):
    sku: str = Field(min_length=1, max_length=60)
    quantity: int = Field(ge=0, le=10000, description="0 removes the line")


class CartIn(BaseModel):
    """POST /cart creates a cart with these lines. PATCH /cart/{id} replaces all its lines."""

    lines: list[CartLineIn] = Field(default_factory=list, max_length=200)


class SenderIn(BaseModel):
    """Pre-filled from the profile. Any field sent here overrides the profile for this order."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=200)
    team: str | None = Field(default=None, max_length=60)
    office: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _email_has_at(cls, value: str | None) -> str | None:
        if value is not None and "@" not in value:
            raise ValueError("email must contain @")
        return value


class RecipientIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    address: str = Field(min_length=3, max_length=300)
    city: str = Field(min_length=1, max_length=100)
    location_type: Literal["office", "home", "event", "other"]
    contact: str = Field(min_length=3, max_length=200, description="phone or email")
    country: str | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description="ISO 3166-1 alpha-2, e.g. KR or AU. Holidays of this country count for ship-by. Blank means the origin country.",
    )

    @field_validator("country")
    @classmethod
    def _known_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        code = value.strip().upper()
        if not is_supported_country(code):
            raise ValueError(f"country {value!r} has no public holiday calendar; use an ISO 3166-1 alpha-2 code")
        return code


class OrderIn(BaseModel):
    cart_id: int
    sender: SenderIn | None = None
    recipient: RecipientIn
    date_needed: date = Field(description="The orderer never picks a ship date.")
    purpose: str | None = Field(default=None, max_length=300)
    headcount: int | None = Field(default=None, ge=1, le=100000)


class FlagDecisionIn(BaseModel):
    decision: Literal["approve", "decline"]
    note: str | None = Field(default=None, max_length=500)


class ApprovalLinkIn(BaseModel):
    """The token from a flag message's approval link (services/approval.py)."""

    token: str = Field(min_length=1, max_length=300)


class ReconciliationDecisionIn(BaseModel):
    decision: Literal["approve", "decline"]
    note: str | None = Field(default=None, max_length=500)


class TrackingEventIn(BaseModel):
    type: Literal["tracking"]
    # The warehouse's ID for this event. A repeat of it is answered 'already processed' (services/webhooks.py).
    event_id: str | None = Field(default=None, min_length=1, max_length=100)
    order_ref: str = Field(min_length=1, max_length=20)
    tracking_number: str = Field(min_length=1, max_length=100)
    carrier: str = Field(min_length=1, max_length=60)


class StockEventIn(BaseModel):
    type: Literal["stock"]
    event_id: str | None = Field(default=None, min_length=1, max_length=100)
    sku: str = Field(min_length=1, max_length=60)
    on_hand: int = Field(ge=0)
    lead_time_days: int | None = Field(default=None, ge=0)


WarehouseEventIn = Annotated[TrackingEventIn | StockEventIn, Field(discriminator="type")]


class HelpMessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class GiftingRequestIn(BaseModel):
    bundle: Literal["bundle-one", "bundle-two", "bundle-three"] | None = None
    details: str = Field(min_length=1, max_length=2000)
    contact: str = Field(min_length=3, max_length=200)
    needed_by: date | None = None


class OnboardingSizesIn(BaseModel):
    """Sizes for merch. Kept only when consent is true (services/onboarding.py)."""

    t_shirt: str | None = Field(default=None, max_length=20)
    hoodie: str | None = Field(default=None, max_length=20)


class OnboardingEventIn(BaseModel):
    """POST /api/webhooks/onboarding. event_id makes a repeat of the same event change nothing."""

    event_id: str = Field(min_length=1, max_length=100)
    employee_id: str = Field(min_length=1, max_length=40, description="The HR id. Never a name.")
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=200)
    office: str = Field(min_length=1, max_length=100, description="The starter's office in the HR record.")
    home_office: str | None = Field(
        default=None,
        max_length=100,
        description="The starter's home office from the sign-up. The kit ships there. Blank means the sign-up gave none: no kit is drafted.",
    )
    start_date: date
    sizes: OnboardingSizesIn = Field(default_factory=OnboardingSizesIn)
    consent: bool = Field(description="True when the employee agrees that their sizes may be used for merch.")

    @field_validator("email")
    @classmethod
    def _email_has_at(cls, value: str) -> str:
        if "@" not in value:
            raise ValueError("email must contain @")
        return value

    @field_validator("home_office")
    @classmethod
    def _blank_home_office_is_none(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip()


class KitOverrideIn(BaseModel):
    """The People team's override of a draft kit (POST /api/admin/starter-kits/{id}/override). Only what is sent changes."""

    note: str = Field(min_length=1, max_length=300, description="Why. Required, and recorded on the order.")
    office: str | None = Field(default=None, max_length=100, description="Change the kit's office (its home office).")
    fulfilment: Literal["on_site", "ship"] | None = Field(default=None, description="on_site: assembled at the office. ship: shipped.")
    ship_by: date | None = Field(default=None, description="Set the ship-by date by hand. Ship kits only.")

    @field_validator("note")
    @classmethod
    def _note_is_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("a note is required")
        return stripped
