"""Seed the demo database: the six Cognition items, offices, demo users, the sizes sheet and sample orders.

Usage (from this folder):
    python seed.py            # seed an empty database
    python seed.py --reset    # drop every table, then seed

Everything here is invented sample data, except the six product names, which come from
the design brief. The four products added on 20 Dec 2026 are the owner's. Stock counts, costs, the office address, people and orders are all
placeholders. Replace them before any real use.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, load_settings
from app.constants import (
    APPAREL_SIZES,
    ONE_SIZE,
    ROLE_MANAGER,
    ROLE_MEMBER,
    ROLE_PEOPLE_TEAM,
)
from app.db import init_db, make_engine, make_session_factory, reset_db, utcnow
from app.errors import ApiError
from app.models import Employee, Office, OfficeStock, Product, SiteVisit, User, Variant
from app.services.sizes_sheet import import_sizes_sheet
from app.services.orders import create_cart, normalise_address, place_order, sender_defaults
from app.services.tracking import apply_tracking
from app.services.warehouse import STUB_LEAD_TIMES, StubWarehouseClient, refresh_lead_times

SIZES_SHEET_PATH = Path(__file__).parent / "data" / "sizes_sheet.csv"

# STUB: placeholder offices. Not real addresses.
OFFICES = [
    {"name": "San Francisco", "address": "100 Placeholder Office Way, San Francisco, CA 94105", "country": "US"},
    {"name": "London", "address": "100 Placeholder Office Way, London EC2A 1AA", "country": "GB"},
]

# Sample stock held at the San Francisco office, for on-site kit assembly (DECISIONS.md, onboarding). STUB.
OFFICE_STOCK = {
    "San Francisco": [(f"CG-TEE-BLK-{size}", 5) for size in APPAREL_SIZES]
    + [(f"CG-HOOD-BLK-{size}", 5) for size in APPAREL_SIZES]
    + [("CG-BTL-STL", 10)],
}

# Demo users. Sign in by sending their email in the X-User-Email header.
USERS = [
    {"email": "member@example.com", "name": "Sample Member", "role": ROLE_MEMBER, "team": "Marketing", "office": "San Francisco"},
    {"email": "manager@example.com", "name": "Sample Manager", "role": ROLE_MANAGER, "team": "Recruiting", "office": "San Francisco"},
    {"email": "people@example.com", "name": "Sample People Team", "role": ROLE_PEOPLE_TEAM, "team": "People", "office": "San Francisco"},
]


# Suggested substitute for out-of-stock hoodie sizes (design v4, product page). Rule is to confirm.
SUBSTITUTES = {"CG-HOOD-BLK-XL": "CG-CREW-BLK-XL", "CG-HOOD-GRY-XL": "CG-CREW-BLK-XL"}


def _apparel(prefix: str, colours: list[tuple[str, str]], *, cost: int, on_hand: int = 60, overrides: dict[str, int] | None = None) -> list[dict]:
    variants = []
    for colour, code in colours:
        for size in APPAREL_SIZES:
            sku = f"CG-{prefix}-{code}-{size}"
            variants.append(
                {
                    "sku": sku,
                    "colour": colour,
                    "size": size,
                    "on_hand": (overrides or {}).get(sku, on_hand),
                    "unit_cost_cents": cost,
                    "substitute_sku": SUBSTITUTES.get(sku),
                }
            )
    return variants


def _one_size(sku: str, colour: str | None, on_hand: int, cost: int) -> dict:
    return {"sku": sku, "colour": colour, "size": ONE_SIZE, "on_hand": on_hand, "unit_cost_cents": cost, "substitute_sku": None}


# The six Cognition items (brief), then four added by the owner (20 Dec 2026) so that "Find substitute" can match
# a whole category. Collections follow the design's screens (v4). Category: the kind of item, which substitutes share.
PRODUCTS: list[dict] = [
    {
        "slug": "devin-otter-plush",
        "name": "Devin otter plush",
        "category": "plush",
        "size_kind": "one_size",
        "collections": ["home", "conference", "marketing"],
        "variants": [_one_size("CG-OTTER-01", None, 96, 1400)],
    },
    {
        "slug": "hoodie",
        "name": "Hoodie",
        "category": "tops",
        "size_kind": "apparel",
        "collections": ["home", "conference", "recruiting", "marketing"],
        "variants": _apparel(
            "HOOD",
            [("Grey", "GRY"), ("Black", "BLK")],
            cost=3800,
            overrides={"CG-HOOD-GRY-M": 50, "CG-HOOD-BLK-XL": 0, "CG-HOOD-GRY-XL": 0},
        ),
    },
    {
        "slug": "crew-neck",
        "name": "Crew neck",
        "category": "tops",
        "size_kind": "apparel",
        "collections": ["conference", "recruiting"],
        "variants": _apparel("CREW", [("Black", "BLK")], cost=2600),
    },
    {
        "slug": "t-shirt",
        "name": "T-shirt",
        "category": "tops",
        "size_kind": "apparel",
        "collections": ["recruiting", "general"],
        "variants": _apparel("TEE", [("Black", "BLK"), ("White", "WHT")], cost=1100, on_hand=200),
    },
    {
        "slug": "denim-hat",
        "name": "Denim hat",
        "category": "headwear",
        "size_kind": "one_size",
        "collections": ["recruiting", "accessories"],
        "variants": [
            _one_size("CG-HAT-DNM", "Washed denim", 80, 1200),
            _one_size("CG-HAT-BLK", "Black", 80, 1200),
            _one_size("CG-HAT-LDN", "Light denim", 80, 1200),
        ],
    },
    {
        "slug": "drink-bottle",
        "name": "Drink bottle",
        "category": "drinkware",
        "size_kind": "one_size",
        "collections": ["general", "accessories", "conference"],
        "variants": [_one_size("CG-BTL-STL", "Steel", 14, 1800)],
    },
    # Added by the owner, 20 Dec 2026. The stock counts are placeholders, like the rest.
    {
        "slug": "puffer-vest",
        "name": "Puffer vest",
        "category": "outerwear",
        "size_kind": "apparel",
        "collections": ["conference", "recruiting"],
        # Medium in black is out, so its product page offers "Find substitute" (the puffer jacket is the match).
        "variants": _apparel(
            "PVEST",
            [("Black", "BLK"), ("Navy", "NVY")],
            cost=4200,
            overrides={"CG-PVEST-BLK-M": 0},
        ),
    },
    {
        "slug": "puffer-jacket",
        "name": "Puffer jacket",
        "category": "outerwear",
        "size_kind": "apparel",
        "collections": ["conference", "recruiting"],
        "variants": _apparel("PJKT", [("Black", "BLK")], cost=6400),
    },
    {
        "slug": "tote-bag",
        "name": "Tote bag",
        "category": "bags",
        "size_kind": "one_size",
        "collections": ["conference", "recruiting"],
        "variants": [_one_size("CG-TOTE-NAT", "Natural", 60, 1400)],
    },
    {
        "slug": "backpack",
        "name": "Backpack",
        "category": "bags",
        "size_kind": "one_size",
        "collections": ["conference", "recruiting"],
        "variants": [_one_size("CG-PACK-BLK", "Black", 40, 3200)],
    },
]


def seed_office_stock(session: Session, today: date) -> None:
    offices = {o.name: o for o in session.scalars(select(Office))}
    for office_name, lines in OFFICE_STOCK.items():
        for sku, on_hand in lines:
            session.add(OfficeStock(office_id=offices[office_name].id, sku=sku, on_hand=on_hand, reserved=0, updated_on=today))
    session.commit()


def seed_catalogue(session: Session) -> None:
    """Offices, users, products and their variants, and lead times from the warehouse stub."""
    for office in OFFICES:
        session.add(
            Office(
                name=office["name"],
                address=office["address"],
                address_key=normalise_address(office["address"]),
                country=office["country"],
            )
        )
    session.flush()
    offices = {o.name: o for o in session.scalars(select(Office))}
    for user in USERS:
        session.add(
            User(
                email=user["email"],
                name=user["name"],
                role=user["role"],
                team=user["team"],
                office_id=offices[user["office"]].id,
            )
        )
    for item in PRODUCTS:
        product = Product(
            slug=item["slug"],
            name=item["name"],
            category=item["category"],
            description="",  # no copy yet: the product page shows no description until the owner supplies one
            collections=item["collections"],
            gear_class="merch",
            size_kind=item["size_kind"],
            image_url=None,  # STUB: no photos yet (first-principles.md section 8)
            active=True,
        )
        for v in item["variants"]:
            product.variants.append(
                Variant(
                    sku=v["sku"],
                    colour=v["colour"],
                    size=v["size"],
                    on_hand=v["on_hand"],
                    reserved=0,
                    unit_cost_cents=v["unit_cost_cents"],
                    substitute_sku=v["substitute_sku"],
                )
            )
        session.add(product)
    session.commit()
    refresh_lead_times(session, StubWarehouseClient(lead_times=STUB_LEAD_TIMES))  # the stored copy is the API's answer, pulled
    seed_office_stock(session, utcnow().date())


def seed_sizes_sheet(session: Session, now: datetime, path: Path = SIZES_SHEET_PATH) -> None:
    """Import the sample sizes sheet. The San Francisco rows are dated July, so the batch shows the stale prompt."""
    import_sizes_sheet(session, raw=path.read_bytes(), source_name=path.name, now=now)
    # Demo link: the member signs in as member@example.com, so their sample row carries that email.
    # The sheet has no email column (see services/sizes_sheet.py). STUB.
    row = session.scalar(select(Employee).where(Employee.employee_id == "E-1001"))
    if row is not None:
        row.email = "member@example.com"
        session.commit()


def _user(session: Session, email: str) -> User:
    return session.scalar(select(User).where(User.email == email))  # type: ignore[return-value]


def seed_sample_orders(session: Session, settings: Settings, now: datetime) -> None:
    member = _user(session, "member@example.com")
    manager = _user(session, "manager@example.com")
    people = _user(session, "people@example.com")
    office_address = OFFICES[0]["address"]

    # 1. A member's hoodies and otter plush, placed 12 days ago, with tracking sent.
    placed_at = now - timedelta(days=12)
    cart = create_cart(
        session,
        member,
        [{"sku": "CG-HOOD-GRY-M", "quantity": 8}, {"sku": "CG-OTTER-01", "quantity": 8}],
        now=placed_at,
    )
    order = place_order(
        session,
        user=member,
        cart=cart,
        sender=sender_defaults(member),
        recipient={
            "name": "Sample Recipient",
            "address": "1 Example Street, Oakland, CA 94601",
            "city": "Oakland",
            "location_type": "home",
            "contact": "recipient@example.com",
        },
        date_needed=(now + timedelta(days=20)).date(),
        purpose="Customer visit",
        headcount=None,
        settings=settings,
        now=placed_at,
    )
    apply_tracking(session, order=order, tracking_number="SAMPLE-TRK-0001", carrier="Sample carrier", now=now - timedelta(days=10))

    # 2. A manager's campus kit: 120 T-shirts of one product, so it is flagged for the People team.
    cart = create_cart(
        session,
        manager,
        [{"sku": "CG-TEE-BLK-M", "quantity": 60}, {"sku": "CG-TEE-WHT-M", "quantity": 60}],
        now=now - timedelta(days=2),
    )
    place_order(
        session,
        user=manager,
        cart=cart,
        sender=sender_defaults(manager),
        recipient={
            "name": "Sample Campus Team",
            "address": "1 Example Campus Road, Berkeley, CA 94720",
            "city": "Berkeley",
            "location_type": "event",
            "contact": "campus@example.com",
        },
        date_needed=(now + timedelta(days=30)).date(),
        purpose="Campus recruiting day, four schools",
        headcount=45,
        settings=settings,
        now=now - timedelta(days=2),
    )

    # 3. The People team restocks the office. Allowed: only the People team can order to an office.
    cart = create_cart(session, people, [{"sku": "CG-TEE-BLK-XL", "quantity": 20}], now=now - timedelta(days=3))
    place_order(
        session,
        user=people,
        cart=cart,
        sender=sender_defaults(people),
        recipient={
            "name": "Office reception (sample)",
            "address": office_address,
            "city": "San Francisco",
            "location_type": "office",
            "contact": "people@example.com",
        },
        date_needed=(now + timedelta(days=14)).date(),
        purpose="Office restock",
        headcount=120,
        settings=settings,
        now=now - timedelta(days=3),
    )

    # 4. A member tries to send to the office. Rejected, and kept on record.
    cart = create_cart(session, member, [{"sku": "CG-TEE-WHT-S", "quantity": 4}], now=now - timedelta(days=1))
    try:
        place_order(
            session,
            user=member,
            cart=cart,
            sender=sender_defaults(member),
            recipient={
                "name": "Sample Member",
                "address": office_address,
                "city": "San Francisco",
                "location_type": "office",
                "contact": "member@example.com",
            },
            date_needed=(now + timedelta(days=21)).date(),
            purpose=None,
            headcount=None,
            settings=settings,
            now=now - timedelta(days=1),
        )
    except ApiError:
        pass  # expected: the rejection is the sample


def seed_sample_visits(session: Session, now: datetime) -> None:
    durations = {"member@example.com": [360, 480, 600], "manager@example.com": [240, 300], "people@example.com": [900, 720, 660]}
    for email, seconds in durations.items():
        user = _user(session, email)
        for index, duration in enumerate(seconds):
            session.add(SiteVisit(user_id=user.id, started_at=now - timedelta(days=3 + 5 * index), duration_seconds=duration))
    session.commit()


def seed_all(session: Session, settings: Settings, now: datetime | None = None) -> None:
    now = now or utcnow()
    seed_catalogue(session)
    seed_sizes_sheet(session, now)
    seed_sample_orders(session, settings, now)
    seed_sample_visits(session, now)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reset", action="store_true", help="drop every table first")
    args = parser.parse_args()

    settings = load_settings()
    engine = make_engine(settings.database_url)
    if args.reset:
        reset_db(engine)
    else:
        init_db(engine)
    factory = make_session_factory(engine)
    with factory() as session:
        if session.scalar(select(func.count(Product.id))):
            raise SystemExit("The database already has products. Run again with --reset to start over.")
        seed_all(session, settings)
    print(f"Seeded {settings.database_url}: {len(PRODUCTS)} products, {len(USERS)} demo users.")
    print("Demo sign-in: send X-User-Email with member@example.com, manager@example.com or people@example.com.")


if __name__ == "__main__":
    main()
