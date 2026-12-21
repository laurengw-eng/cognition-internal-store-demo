"""Shared names: roles, order and stock states, sizes. Source notes are in DECISIONS.md."""

# Roles (first-principles.md section 6 and the brief's access rule).
ROLE_MEMBER = "member"
ROLE_MANAGER = "manager"
ROLE_PEOPLE_TEAM = "people_team"
ROLES = (ROLE_MEMBER, ROLE_MANAGER, ROLE_PEOPLE_TEAM)

# Where a parcel can go. "office" is also detected from the address (see services/orders.py).
LOCATION_TYPES = ("office", "home", "event", "other")

# Apparel sizes (first-principles.md section 8: XS to XXL). One-size items use ONE_SIZE.
APPAREL_SIZES = ("XS", "S", "M", "L", "XL", "XXL")
ONE_SIZE = "One size"

# Order statuses.
ORDER_REJECTED = "rejected"    # refused at placement; kept for the record, never reserves stock
ORDER_PLACED = "placed"        # placed; receipts sent; stock reserved (a large order is placed too, and flagged for visibility)
ORDER_SHIPPED = "shipped"      # tracking number received from the warehouse
ORDER_CANCELLED = "cancelled"  # cancelled by the orderer or People team within the window
ORDER_DECLINED = "declined"    # an open kit draft, declined when its employee withdraws consent
# Orders that count as real demand and spend.
LIVE_ORDER_STATUSES = (ORDER_PLACED, ORDER_SHIPPED)

# Flags are for visibility only (owner's decision, 21 Dec 2026): nothing approves or declines one.
FLAG_VISIBILITY = "visibility"

# Stock states, sorted in this order on the People team's stock view (first-principles.md section 10).
STOCK_OUT = "out_of_stock"
STOCK_LOW = "low_stock"
STOCK_IN = "in_stock"
STOCK_RANK = {STOCK_OUT: 0, STOCK_LOW: 1, STOCK_IN: 2}

# Budget ledger entry kinds (services/ledger.py). Charges are positive, reversals negative.
LEDGER_CHARGE = "charge"
LEDGER_REVERSAL = "reversal"
# Where the money comes from: a team's budget, or the company's (starter kits; owner's answer 3, 17 Dec 2026).
FUNDING_TEAM = "team"
FUNDING_COMPANY = "company"

# Gear classes. Conference gear shows counts only to members (first-principles.md section 6).
GEAR_MERCH = "merch"
GEAR_CONFERENCE = "conference_gear"

# Outbox channels. Nothing is sent: every row is recorded and logged.
CHANNEL_EMAIL = "email"
CHANNEL_SMS = "sms"
CHANNEL_PEOPLE_TEAM = "people_team"
CHANNEL_WAREHOUSE = "warehouse"

# ---- Onboarding (DECISIONS.md, 'Added 17 Dec 2026 (onboarding)') -------------------------

# Order kinds. A starter kit is drafted by the onboarding webhook; everything else is a standard order.
ORDER_KIND_STANDARD = "order"
ORDER_KIND_KIT = "starter_kit"

# A kit waits here until the People team approves it. No charge and no shipment before that.
ORDER_DRAFT_PENDING = "draft_pending_approval"

# How a starter kit is fulfilled, decided when the draft is made.
FULFIL_ON_SITE = "on_site"  # the office holds the whole kit: assembled there
FULFIL_SHIP = "ship"        # shipped from the warehouse by the ship-by date

# The onboarding to-do (one per employee).
TODO_OPEN = "open"
TODO_DONE = "appropriately_onboarded"

# People team tasks.
TASK_OPEN = "open"
TASK_DONE = "done"
TASK_CANCELLED = "cancelled"
TASK_ASSEMBLE_ON_SITE = "assemble_kit_on_site"
TASK_SHIP_KIT = "ship_kit"
KIT_TASK_KINDS = (TASK_ASSEMBLE_ON_SITE, TASK_SHIP_KIT)
# The sign-up gave no home office, so no kit can be drafted. The People team queue holds this until a home office arrives.
TASK_CONFIRM_HOME_OFFICE = "confirm_home_office"

# Starter kit contents. The owner's brief refers to an existing kit definition, but this repository has
# none, so this list is the build's own. The colours are TO CONFIRM. Sizes come from the onboarding event.
ITEM_T_SHIRT = "T-shirt"
ITEM_HOODIE = "Hoodie"
ITEM_BOTTLE = "Drink bottle"
KIT_CONTENTS = (
    {"product": ITEM_T_SHIRT, "colour": "Black", "size_field": "t_shirt_size"},
    {"product": ITEM_HOODIE, "colour": "Black", "size_field": "hoodie_size"},
    {"product": ITEM_BOTTLE, "colour": "Steel", "size_field": None},  # one size
)

# Apparel items the sizes sheet and the office batch count, with the employee field that holds each size.
SIZED_ITEMS = ((ITEM_T_SHIRT, "t_shirt_size"), (ITEM_HOODIE, "hoodie_size"))

# ---- Warehouse update rules (first-principles.md section 14; DECISIONS.md section M) ----------

# Reconciliation items: a warehouse update the backend will not apply on its own.
RECON_EVENT_CONFLICT = "event_conflict"        # same event ID, different details: refused with 409
RECON_TRACKING_REPLACED = "tracking_replaced"  # order already had a tracking number; a different one came
RECON_OPEN = "open"
RECON_APPROVED = "approved"
RECON_DECLINED = "declined"

# Flag thresholds per product, in units counted across all sizes and colours (owner, 21 Dec 2026).
# An order over a product's limit is flagged for visibility. Products not listed use the default in config.
FLAG_THRESHOLDS: dict[str, int] = {
    "Devin otter plush": 250,
    "T-shirt": 80,
    "Hoodie": 50,
    "Crew neck": 50,
    "Denim hat": 75,
    "Drink bottle": 80,
    "Puffer vest": 40,
    "Puffer jacket": 40,
    "Tote bag": 80,
    "Backpack": 40,
}

