"""SQLAlchemy 2.0 tables for the merch store."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Office(Base):
    __tablename__ = "offices"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    # STUB: seed data uses a placeholder address. Replace before any real use.
    address: Mapped[str] = mapped_column(String(300))
    address_key: Mapped[str] = mapped_column(String(300), index=True)  # normalised, see services/orders.py


class User(Base):
    """Demo users. Login is a header (X-User-Email) for the demo only; see README."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20))  # member | manager | people_team
    team: Mapped[str] = mapped_column(String(60))
    office_id: Mapped[int | None] = mapped_column(ForeignKey("offices.id"), nullable=True)

    office: Mapped[Office | None] = relationship()


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    collections: Mapped[list] = mapped_column(JSON, default=list)  # e.g. ["conference", "recruiting"]
    gear_class: Mapped[str] = mapped_column(String(30), default="merch")
    size_kind: Mapped[str] = mapped_column(String(20))  # "apparel" or "one_size"
    # STUB: no photos yet. First-principles.md section 8: default is company-owned photos. DECISIONS.md.
    image_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    variants: Mapped[list[Variant]] = relationship(back_populates="product", order_by="Variant.id")


class Variant(Base):
    """One SKU: a product in one colour and one size. Stock lives here."""

    __tablename__ = "variants"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    sku: Mapped[str] = mapped_column(String(60), unique=True)
    colour: Mapped[str | None] = mapped_column(String(40), nullable=True)
    size: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # on_hand is the vendor's count (set by the warehouse). reserved is orders placed but not shipped.
    on_hand: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    lead_time_days: Mapped[int] = mapped_column(Integer, default=0)  # from the warehouse stub
    unit_cost_cents: Mapped[int] = mapped_column(Integer, default=0)  # People team only
    substitute_sku: Mapped[str | None] = mapped_column(String(60), nullable=True)  # to confirm how chosen

    product: Mapped[Product] = relationship(back_populates="variants")

    @property
    def available(self) -> int:
        return self.on_hand - self.reserved


class Cart(Base):
    __tablename__ = "carts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime)

    lines: Mapped[list[CartLine]] = relationship(
        back_populates="cart", cascade="all, delete-orphan", order_by="CartLine.id"
    )


class CartLine(Base):
    __tablename__ = "cart_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("carts.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"))
    quantity: Mapped[int] = mapped_column(Integer)

    cart: Mapped[Cart] = relationship(back_populates="lines")
    variant: Mapped[Variant] = relationship()


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    ref: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)  # "MRC-2001"
    status: Mapped[str] = mapped_column(String(20), index=True)
    placed_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    placed_by_role: Mapped[str] = mapped_column(String(20))  # snapshot, used by the office KPI
    created_at: Mapped[datetime] = mapped_column(DateTime)
    placed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    sender_name: Mapped[str] = mapped_column(String(120))
    sender_email: Mapped[str] = mapped_column(String(200))
    sender_team: Mapped[str] = mapped_column(String(60))  # spend is counted against this
    sender_office: Mapped[str | None] = mapped_column(String(100), nullable=True)

    recipient_name: Mapped[str] = mapped_column(String(120))
    recipient_address: Mapped[str] = mapped_column(String(300))
    recipient_city: Mapped[str] = mapped_column(String(100))
    recipient_location_type: Mapped[str] = mapped_column(String(20))
    recipient_contact: Mapped[str] = mapped_column(String(200))
    to_office: Mapped[bool] = mapped_column(Boolean, default=False)

    date_needed: Mapped[date] = mapped_column(Date)  # the orderer's date; no ship date is chosen by them
    ship_by: Mapped[date | None] = mapped_column(Date, nullable=True)  # scheduled by the system
    cancel_cutoff: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    purpose: Mapped[str | None] = mapped_column(String(300), nullable=True)
    headcount: Mapped[int | None] = mapped_column(Integer, nullable=True)

    total_cost_cents: Mapped[int] = mapped_column(Integer, default=0)  # People team only

    rejection_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    purpose_question: Mapped[str | None] = mapped_column(String(300), nullable=True)

    tracking_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    carrier: Mapped[str | None] = mapped_column(String(60), nullable=True)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    lines: Mapped[list[OrderLine]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderLine.id"
    )
    flag: Mapped[Flag | None] = relationship(back_populates="order", uselist=False)


class OrderLine(Base):
    __tablename__ = "order_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    variant_id: Mapped[int] = mapped_column(ForeignKey("variants.id"))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_cost_cents: Mapped[int] = mapped_column(Integer, default=0)  # snapshot at placement

    order: Mapped[Order] = relationship(back_populates="lines")
    variant: Mapped[Variant] = relationship()


class Flag(Base):
    """A flagged order waiting for the People team's decision."""

    __tablename__ = "flags"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    threshold: Mapped[int] = mapped_column(Integer)
    breaches: Mapped[dict] = mapped_column(JSON)  # {product name: total quantity}
    context: Mapped[dict] = mapped_column(JSON)  # purpose, date needed, location, headcount
    created_at: Mapped[datetime] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(500), nullable=True)

    order: Mapped[Order] = relationship(back_populates="flag")


class OutboxMessage(Base):
    """Every message the system would send. Recorded here and logged; nothing is delivered."""

    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(20))  # email | sms | people_team | warehouse
    kind: Mapped[str] = mapped_column(String(40), index=True)  # receipt | tracking | flag | ...
    recipient: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class WarehouseEvent(Base):
    """Every stock update received from the warehouse (webhook or poll), kept as received."""

    __tablename__ = "warehouse_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(60), index=True)
    on_hand: Mapped[int] = mapped_column(Integer)
    lead_time_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(String(20))  # webhook | poll
    received_at: Mapped[datetime] = mapped_column(DateTime)


class SizeImport(Base):
    """One CSV import of employee sizes. Batches record which import they were built from."""

    __tablename__ = "size_imports"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_name: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    row_count: Mapped[int] = mapped_column(Integer)
    headcount_confirmed_on: Mapped[date] = mapped_column(Date)  # when People team confirmed the headcount
    imported_at: Mapped[datetime] = mapped_column(DateTime)

    rows: Mapped[list[SizeRow]] = relationship(back_populates="size_import", cascade="all, delete-orphan")


class SizeRow(Base):
    """One person's size for one item. Personal data: People team only. Holds no names."""

    __tablename__ = "size_rows"
    __table_args__ = (UniqueConstraint("import_id", "person_ref", "item"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    import_id: Mapped[int] = mapped_column(ForeignKey("size_imports.id"), index=True)
    office_id: Mapped[int] = mapped_column(ForeignKey("offices.id"), index=True)
    person_ref: Mapped[str] = mapped_column(String(40))  # opaque id from the HR export, not a name
    item: Mapped[str] = mapped_column(String(120))  # product name, e.g. "Hoodie"
    size: Mapped[str] = mapped_column(String(20))

    size_import: Mapped[SizeImport] = relationship(back_populates="rows")


class HelpMessage(Base):
    __tablename__ = "help_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    reply: Mapped[str] = mapped_column(Text)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class GiftingRequest(Base):
    __tablename__ = "gifting_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    bundle: Mapped[str | None] = mapped_column(String(60), nullable=True)
    details: Mapped[str] = mapped_column(Text)
    contact: Mapped[str] = mapped_column(String(200))
    needed_by: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class SiteVisit(Base):
    """Page-time analytics for the store. STUB: seeded with sample visits; no real tracking yet."""

    __tablename__ = "site_visits"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    duration_seconds: Mapped[int] = mapped_column(Integer)


class WebhookEvent(Base):
    """One warehouse event ID that was processed. A repeat of the ID changes nothing (services/webhooks.py).

    Written in the same transaction as the event's effects, so a failed event leaves no row and can be retried.
    """

    __tablename__ = "webhook_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[str] = mapped_column(String(100), unique=True)
    event_type: Mapped[str] = mapped_column(String(20))  # tracking | stock
    result: Mapped[str] = mapped_column(String(40))  # the result returned the first time
    received_at: Mapped[datetime] = mapped_column(DateTime)


class LedgerEntry(Base):
    """Budget ledger. A charge per order line when it is placed (or approved, if flagged); a reversal on cancel.

    Amounts are integer cents and signed: charges are positive, reversals are the equal and opposite
    negative amount. Spend for a team and period is the sum of amounts (services/kpis.py).
    """

    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'charge' AND amount >= 0) OR (kind = 'reversal' AND amount <= 0)",
            name="ck_ledger_entries_sign",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    team: Mapped[str] = mapped_column(String(60), index=True)  # the sender's team, as the order records it
    office: Mapped[str | None] = mapped_column(String(100), nullable=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    amount: Mapped[int] = mapped_column(Integer)  # cents; signed
    kind: Mapped[str] = mapped_column(String(10))  # charge | reversal
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(120), unique=True)  # e.g. charge:12:34, reversal:charge:12:34
