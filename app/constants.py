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
ORDER_FLAGGED = "flagged"      # placed, waiting for a People team decision; stock is reserved
ORDER_PLACED = "placed"        # placed; receipts sent; stock reserved
ORDER_SHIPPED = "shipped"      # tracking number received from the warehouse
ORDER_CANCELLED = "cancelled"  # cancelled by the orderer or People team within the window
ORDER_DECLINED = "declined"    # People team declined a flagged order
# Orders that count as real demand and spend.
LIVE_ORDER_STATUSES = (ORDER_PLACED, ORDER_SHIPPED)

# Flag decisions.
FLAG_PENDING = "pending"
FLAG_APPROVED = "approved"
FLAG_DECLINED = "declined"

# Stock states, sorted in this order on the People team's stock view (first-principles.md section 10).
STOCK_OUT = "out_of_stock"
STOCK_LOW = "low_stock"
STOCK_IN = "in_stock"
STOCK_RANK = {STOCK_OUT: 0, STOCK_LOW: 1, STOCK_IN: 2}

# Budget ledger entry kinds (services/ledger.py). Charges are positive, reversals negative.
LEDGER_CHARGE = "charge"
LEDGER_REVERSAL = "reversal"

# Gear classes. Conference gear shows counts only to members (first-principles.md section 6).
GEAR_MERCH = "merch"
GEAR_CONFERENCE = "conference_gear"

# Outbox channels. Nothing is sent: every row is recorded and logged.
CHANNEL_EMAIL = "email"
CHANNEL_SMS = "sms"
CHANNEL_PEOPLE_TEAM = "people_team"
CHANNEL_WAREHOUSE = "warehouse"
