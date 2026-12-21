"""Settings, read from environment variables and from a .env file if one exists.

Nothing secret has a default. WAREHOUSE_WEBHOOK_SECRET is empty unless you set it,
and the warehouse webhook refuses every call while it is empty. See .env.example.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()  # reads ./.env if present; real environment variables win


# Approval links (services/approval.py). The demo defaults are for the demo only: set APPROVAL_LINK_SECRET
# to a long random value anywhere else.
DEMO_APPROVAL_LINK_SECRET = "demo-only-approval-link-secret"
DEMO_PUBLIC_BASE_URL = "https://cognition-internal-store-demo.vercel.app"


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, str(default)))


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./merch.db"
    warehouse_webhook_secret: str = ""  # no default on purpose
    onboarding_webhook_secret: str = ""  # no default on purpose; refuses every call while empty
    # Sender shown on starter kits drafted by the onboarding webhook. STUB: a demo address.
    people_team_email: str = "people@example.com"
    # Brief: default 100 of one item. Flagged when a product's total is ABOVE this. DECISIONS.md.
    flag_threshold: int = 100
    # Low stock: fewer than this many available. Not in the source docs; DECISIONS.md, to confirm.
    low_stock_threshold: int = 20
    # Headcount older than this is flagged as stale. To confirm.
    stale_headcount_days: int = 30
    # First-principles.md section 11: free cancellation for five minutes.
    free_cancel_minutes: int = 5
    # Shipping schedule, in business days (owner's answer, 17 Dec 2026): processing 1, transit 5 (UPS),
    # plus a 1-day buffer. Public holidays in the origin and destination countries are skipped.
    processing_days: int = 1
    transit_days: int = 5
    shipping_buffer_days: int = 1
    # Where stock ships from. Its holidays count with each destination's (services/business_days.py). TO CONFIRM.
    origin_country: str = "US"
    # First-principles.md section 9: insight when stock is under about 40 days of demand.
    reorder_cover_days: int = 40
    demand_window_days: int = 30
    # Approval links in flag messages: signs the tokens, and sets the site the link opens (the live demo by default).
    approval_link_secret: str = DEMO_APPROVAL_LINK_SECRET
    public_base_url: str = DEMO_PUBLIC_BASE_URL


def load_settings() -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", "sqlite:///./merch.db"),
        warehouse_webhook_secret=os.environ.get("WAREHOUSE_WEBHOOK_SECRET", ""),
        onboarding_webhook_secret=os.environ.get("ONBOARDING_WEBHOOK_SECRET", ""),
        people_team_email=os.environ.get("PEOPLE_TEAM_EMAIL", "people@example.com"),
        flag_threshold=_int("FLAG_THRESHOLD", 100),
        low_stock_threshold=_int("LOW_STOCK_THRESHOLD", 20),
        stale_headcount_days=_int("STALE_HEADCOUNT_DAYS", 30),
        free_cancel_minutes=_int("FREE_CANCEL_MINUTES", 5),
        processing_days=_int("PROCESSING_DAYS", 1),
        transit_days=_int("TRANSIT_DAYS", 5),
        shipping_buffer_days=_int("SHIPPING_BUFFER_DAYS", 1),
        origin_country=os.environ.get("ORIGIN_COUNTRY", "US"),
        approval_link_secret=os.environ.get("APPROVAL_LINK_SECRET") or DEMO_APPROVAL_LINK_SECRET,
        public_base_url=os.environ.get("PUBLIC_BASE_URL") or DEMO_PUBLIC_BASE_URL,
    )
