# Decisions

Every rule in this build, where it comes from, and what still needs confirming.

**Source keys**
- **FP §n**: `docs/first-principles.md` in the people-ops case study, section n.
- **Brief**: the build brief for this backend (phase one scope, API list, roles, flag default).
- **Design v4**: the Blob design record `d_f72bf8c2fe6aea96b4c0` ("Cognition merch store: desktop design (v4)"), screens 1 to 12.
- **Ours**: a choice made while building, where no source decides it. Each one is also listed under "To confirm".

Items marked **TO CONFIRM** need an owner's decision. The code works with the value shown; change the setting or the rule when the answer comes in.

---

## 1. Stack

- Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite, pytest. *Source: Brief.*
- **TO CONFIRM:** the stack is the brief's choice. Nothing in the source docs names it.
- No Stripe checkout and no card payment. *Source: Brief (scope correction).* Stripe is a later, optional module.

## 2. Catalogue and stock

| Rule | Source | Notes |
|---|---|---|
| Six Cognition items only: Devin otter plush, Hoodie, Crew neck, T-shirt, Denim hat, Drink bottle | Brief; Design v4 screens 1–7, 10 | The design's home screen also shows **Tote bag** and **Socks**. They are not in the brief's list, so they are not built. **TO CONFIRM:** whether they are in phase one. |
| Sizes: XS to XXL for apparel; one size for hats, bottle, plush | FP §8; Brief | |
| Colours: Hoodie black and grey; T-shirt black and white; Denim hat denim, black, light denim; Crew neck black; bottle steel | FP §10 (colours); Brief | |
| SKU format `CG-<ITEM>-<COLOUR>-<SIZE>` | Ours | Design SKUs (e.g. `CG-HOOD-GRY-M`, `CG-BTL-STL`) are kept where the design shows one. |
| Anything in stock can be ordered; more than available is refused with `"N in stock"` | FP §11; Brief; Design v4 screen 10 | Available = on-hand minus reserved. |
| Stock is reserved when an order is placed, released on cancel or decline | Ours | **TO CONFIRM:** reserve at placement, not at shipment. |
| Out of stock: shown greyed, with the estimated lead time and a suggested substitute | FP §11; FP §10 (stock wording); Design v4 screen 10 | Hoodie XL (both colours) is out, with a 21-day lead time (Brief). Design shows only the grey XL out. **TO CONFIRM:** black XL too. |
| Substitute: Crew neck, black, XL for both hoodie XL SKUs | Design v4 screen 10 (grey XL only) | Set by hand in seed data. **TO CONFIRM:** how a substitute is chosen. |
| Lead times come from the warehouse stub | Brief; FP §11 | Stored per SKU and refreshed by `refresh_lead_times`. |
| Low stock: fewer than 20 available | Ours; Design v4 (drink bottle "14 left" shown as low) | **TO CONFIRM:** threshold (env `LOW_STOCK_THRESHOLD`). |
| Stock board order: out of stock, then low, then in stock; ties by product then SKU | FP §10 (warehouse stock order); Brief | |
| Warehouse on-hand is the vendor's count and the truth for availability. If reserved orders exceed it, the row carries a warning. | FP §9 | **TO CONFIRM:** who reconciles the two counts and how often (FP §9 leaves this open). |
| Product photos: none in this build | FP §8 (photos) | Default would be company-owned photos. **TO CONFIRM.** |
| Prices: none on the public catalogue. Unit cost is returned to the People team only. | FP §6; FP §11 | The only money field is unit cost (sample values). **TO CONFIRM:** whether there are separate sale prices. |

## 3. Carts and ordering

| Rule | Source | Notes |
|---|---|---|
| Cart flow: cart, sender, recipient, date needed, placed | FP §10 (five steps) | |
| Sender is pre-filled from the profile and editable on the order | FP §10 step 2 | Editable fields: name, email, team, office. **TO CONFIRM:** whether email should be editable. |
| Recipient: name, address, city, location type, contact (phone or email) are all required | FP §10 step 3 | Location types: office, home, event, other. **TO CONFIRM:** the list of location types. |
| The orderer picks a date needed, never a ship date | FP §10 step 4; FP §11 | |
| Date needed must allow processing plus transit: 2 + 5 days from today (7 days) | Ours | Earlier dates are refused. **TO CONFIRM:** the processing and transit days (env `PROCESSING_DAYS`, `TRANSIT_DAYS`). |
| The system sets ship-by = date needed minus 7 days | FP §11 (shipping) | The schedule is recorded only. No carrier or warehouse pick job is created. |
| Cart lines for one SKU are added together | Ours | |
| Headcount and purpose are optional at placement | Ours | Flagged orders may lack them; the flag shows what is missing. **TO CONFIRM:** make purpose and headcount required for flagged orders. |
| Order references start at MRC-2001 | Ours (design shows MRC-2291 as a sample) | |

## 4. Office rule

- Only People team users may order to an office address. Others get status `rejected`, a reason, and a purpose question, and the attempt is recorded. *Source: FP §11; Brief; FP §6 (office orders).*
- An address counts as an office when the location type is `office`, or when the normalised address matches an office address (case, punctuation and spacing ignored). *Source: FP §11 ("anyone who enters an office address"); the matching method is Ours.*
- The purpose question wording is ours. **TO CONFIRM.**
- Office addresses are placeholders in seed data. **TO CONFIRM:** the real list.

## 5. Flags

- An order is flagged when the total quantity of one product (all sizes and colours together) is above the threshold. Default 100, so exactly 100 is not flagged. *Source: Brief (default 100 of one item); FP §6 (context-based flags, not a flat cap); FP §11 ("larger orders are flagged").*
- **TO CONFIRM:** "above" versus "at or above"; counting per product versus per variant; the default value (env `FLAG_THRESHOLD`).
- A flagged order is saved with status `flagged`, and its stock is reserved. The flag goes to the People team queue with purpose, date needed, location, headcount and sender team. *Source: Brief; FP §6.*
- The People team decides: approve places the order and sends receipts; decline releases its stock and emails the sender. No Slack message is sent. *Source: FP §6; Brief.*
- **TO CONFIRM:** the decline email to the sender (ours), and receipts being sent on approval rather than at submission (ours).
- A flag is closed when the order is cancelled before a decision. *Ours.* **TO CONFIRM.**
- Approving a flagged order after its ship-by date is not blocked. **TO CONFIRM.**
- Caps are phase two and are not enforced. *Source: Brief; FP §11.*

## 6. Receipts, tracking and cancellation

| Rule | Source | Notes |
|---|---|---|
| Receipt to sender and recipient at placement (or at approval for flagged orders) | FP §10 step 5; Brief | |
| Recipient contact with no `@` is recorded as an SMS message | Ours | **TO CONFIRM:** SMS for phone-only recipients. Nothing is sent. |
| Tracking emails to sender and recipient when the warehouse sends a tracking number | FP §10 (tracking emails); Brief | Recorded in the outbox, one per person. |
| A repeat webhook with the same tracking number sends nothing | Ours | Idempotent. |
| A new tracking number sends again | Ours | **TO CONFIRM.** |
| Cancel free for 5 minutes after placing | FP §11; FP §10 step 5; Brief | Inclusive at exactly 5 minutes. Env `FREE_CANCEL_MINUTES`. |
| After 5 minutes, cancel until a cut-off date before shipping is scheduled | FP §11; Brief | Cut-off = start of the day before ship-by. **TO CONFIRM:** the cut-off day, since the sources say "a set date" without naming it. |
| The orderer may cancel their own order. The People team may cancel any order. The window applies to both. | Ours | **TO CONFIRM:** whether the People team can cancel outside the window. |
| Shipped orders cannot be cancelled | Ours | |
| Corrections go through the help chat, which escalates to the People team | FP §11; FP §10 (help) | |

## 7. Help chat (phase one)

- Gives help only. Matches keywords to a short FAQ (cancel, tracking, stock, office). Anything unmatched gets an escalation to the People team (an outbox message). *Source: Brief (phase one gives help and escalates); FP §10 ("Phase one gives help only"); FAQ wording is Ours.*
- No language model. The FAQ and its keywords are a stub. **TO CONFIRM** the escalation threshold.

## 8. Roles and access

| Role | Can | Source |
|---|---|---|
| member | Catalogue; own carts and orders; help; gifting | Brief (members see less) |
| manager | Everything a member can; KPIs; stock; read-only flags for their own team | FP §6 (managers have full access) narrowed, see below |
| people_team | Everything, including spend, flag decisions, office batch, all orders | FP §6; Brief |

- **Narrowed, TO CONFIRM:** FP §6 says managers have full access, as the People team does. Cost (spend, unit cost, order totals) is limited to the People team, as FP §6 and FP §8 say. Sizes (the office batch) are also limited to the People team (FP §8). Managers see KPIs and stock only.
- Conference gear: members see counts only, with no variants, no description, and no collections. *Source: FP §6 ("not conference gear… counts may be needed without contents"); Brief.* None of the six items is conference gear, so this is tested on a test product. **TO CONFIRM:** which products count as conference gear.
- Sign-in is by the `X-User-Email` header against the users table. This is a demo stub. *Source: Brief (authentication beyond a header-based user is out of scope).*

## 9. Office batch and sizes

- Pre-filled counts by item and size for an office, from an imported sizes CSV. *Source: FP §8; Brief (model as an import from CSV).*
- Each import records its SHA-256 and the headcount date. A batch records which import it used. *Source: FP §8 (conflict: "record the sheet version it was built from").*
- Stale headcount: older than 30 days is flagged, with the message from FP §8. **TO CONFIRM:** the 30-day threshold (env `STALE_HEADCOUNT_DAYS`).
- Totals: one row per item, plus a total row by size and overall. *Source: FP §10 (batch totals).*
- Personal data: each size row holds an opaque person reference, never a name. The batch endpoint is People team only. *Source: FP §8 (conflict: personal data needs access limits).* **TO CONFIRM:** retention period, and the onboarding notice.
- **Not built:** the People team's confirm-and-send step. FP §8 wants a person to confirm each batch before the vendor sees it, at least in phase one. Nothing is sent to the vendor here.
- The sizes sheet is taken as a CSV export. The Excel and Apps Script side is not built. *Source: FP §8; Brief.*

## 10. Warehouse

- The webhook (`POST /api/webhooks/warehouse`) needs the header `X-Warehouse-Secret`, compared in constant time. With no secret configured it refuses every call (503). *Source: Brief.*
- Stock events set on-hand and lead time. Each is kept in `warehouse_events`. Tracking events set the tracking number and status.
- Demand snapshot: live orders by SKU, sender's office and sender's team, over 30 days. Pushed to the warehouse interface and recorded in the outbox. *Source: FP §9; Brief (pluggable interface, stubbed warehouse).*
- **Not built:** the scheduled push "every few minutes" (FP §9). `python -m app.services.warehouse` runs it by hand. **TO CONFIRM:** scheduler and interval.
- Insights, per SKU, each naming one action. *Source: FP §9.*
  - Stock-out: available is 0.
  - Reorder: under 40 days of cover at the last 30 days' demand (env `REORDER_COVER_DAYS` is fixed at 40 in code).
  - Each insight names the largest recent order for that SKU, so a one-off event is visible as its cause. *Source: FP §9 ("show the event they came from").*
  - The action is "Draft a reorder for the People team to approve". Nothing is sent automatically. *Source: FP §9.*
  - **TO CONFIRM:** a limit of one insight per SKU per week (FP §9 asks for it; not built).

## 11. KPIs and spend

Definitions from FP §7 (approved 17 Dec 2026). The baseline is not measured yet, so no targets are set beyond those in FP §7.

| KPI | How it is computed here | Source / to confirm |
|---|---|---|
| Average time on website per user | Mean of each user's average visit length over 30 days, in minutes. Data is `site_visits`, seeded with sample visits. | FP §7 (existing page-time analytics). **TO CONFIRM:** the averaging, and the real data source. |
| Weekly requests to the People team | Count of People-team messages in the last 7 days: help escalations, flags, gifting requests. Each counts separately. | FP §7 ("repeat requests count separately"). **TO CONFIRM:** Slack history is not counted; the request log is this outbox. |
| Month-over-month spend increase | This month to date, against the same number of days of last month. Spend is the budget ledger by sender team (from 17 Dec 2026; before that, placed and shipped orders). None when last month is zero. People team only. | FP §7. **TO CONFIRM:** the same-days comparison (ours, to avoid a part month against a whole month). |
| Orders to the office | Placed or shipped orders to an office, this week. Also shows the count not placed by the People team. Target is zero for the latter. | FP §7 (zero except People team orders). |
| Guard: completed orders | Placed or shipped orders in the last 7 days. | FP §7. **TO CONFIRM:** "completed" means placed or shipped. |
| Spend by team | Monthly or yearly, by sender team, from the budget ledger: charges minus reversals (from 17 Dec 2026; before that, placed and shipped orders at placement). People team only. | FP §6; Brief. **TO CONFIRM:** whether spend belongs to the sender's team or the requester's. |

## 12. Gifting

- Three bundles, with audience text from design screen 6. Their contents are empty, marked "to confirm" on the design. *Source: Design v4 screen 6.*
- The custom request goes to the People team queue. *Source: Design v4 screen 6; Brief.*
- The gifting endpoints are not in the brief's API list. They are added to cover screen 6. **TO CONFIRM.**

## 13. Times, money and storage

- Money in cents, as integers. *Ours.*
- Timestamps stored as naive UTC. *Ours.*
- Orders are never deleted. Rejected orders are kept. *Ours.*

## 14. Stubs (nothing leaves this service)

| Stub | Where | What replaces it |
|---|---|---|
| Sign-in by header | `app/deps.py` | SSO |
| Outbox: email, SMS, People team queue, Slack-free decisions | `app/services/outbox.py` | A sender that reads unsent rows |
| Warehouse API | `app/services/warehouse.py` (`StubWarehouseClient`) | The vendor's API behind the `WarehouseClient` interface |
| Help chat | `app/services/help.py` | A model or the page-acting phase two |
| Shipping and carrier | `app/services/shipping.py` | Carrier and warehouse pick integration |
| Page-time analytics | `site_visits` table, seeded | The existing analytics |
| Photos | `products.image_url` (empty) | Company-owned photos (FP §8) |
| Scheduler | none (manual `python -m app.services.warehouse`) | Cron or a worker |
| Payments | none | Out of scope (Brief) |

## 15. Design and brief differences

- Design v4 screen 12 shows a "2 per week" office-orders KPI. Under the office rule, that count can only be above zero for People team orders. The build reports both numbers.
- Design v4 screen 8, step 5 shows a cancel cut-off of "January 2" beside a sample order. That date is sample text, so no date is taken from it.
- Design v4 stock figures (for example hoodie stock 212) are sample figures. Seed stock is per SKU and sample only.
- Order references: the design's sample reads MRC-2291; this build starts at MRC-2001. The stock message uses the brief's wording ("50 in stock").

---

## Added 17 Dec 2026

Three features from the owner's instruction of 17 Dec 2026. The instruction gave what to build. The reasons below are drawn from `docs/first-principles.md` (sections 6, 7, 10 and 11), because the owner's own words on the reasons were not in the brief. **TO CONFIRM** with the owner that each reason is right.

### A. Idempotent warehouse webhooks

- **What it does.** A warehouse event (`tracking` or `stock`) may carry an `event_id`. The first time an ID arrives, the event is processed and the ID is stored in `webhook_events`, whose `event_id` is unique. The ID is written in the same transaction as the event's effects. A repeat of the ID returns 200 with `{"result": "already_processed", "message": "already processed"}` and changes nothing: no tracking email, no stock change, no second outbox row. A failed event (unknown order, or an order that cannot take tracking) is rolled back with its ID, so the warehouse can retry it.
- **Why.** Owner's instruction: a repeated warehouse message must not send a second tracking email or change stock again. Repeat emails are confusion the People team has to answer (first-principles.md section 7, "confusion and troubleshooting").
- **Payments analogy.** Idempotent webhook handling, as in Stripe's event IDs: the receiver records each event ID it has handled, acknowledges a repeat, and does not act on it again.
- **Open questions.**
  - Should `event_id` be required? It is optional here, so existing callers and tests keep working. An event without an ID keeps the older rule: a tracking number already on the order sends nothing new.
  - How long to keep `webhook_events` rows (retention period). Not set.
  - A repeated ID with a different body is answered "already processed" and ignored. Should it be refused with 409 instead, so a warehouse fault shows?

### B. Refund on cancel

- **What it does.** Cancelling inside the cancel window writes one reversal per budget charge on the order: the same amount, negated, with the same team and office, keyed to the charge. Cancelling after the cut-off is refused (409) and writes nothing. Cancelling an order that is already cancelled returns the order (200) and writes nothing, so no charge is reversed twice. **Changed:** a second cancel used to return 409; it now returns 200.
- **Why.** Owner's instruction: a cancelled order should stop counting against the team's budget. First-principles.md section 7 asks that any increase in spend is explained; an order that was cancelled but still counted would be an unexplained increase.
- **Payments analogy.** Refund or void: a reversing entry that points at the original payment, so the history stays and nothing is deleted.
- **Open questions.**
  - Does a reversal refund a budget, or only offset the spend total? There is no budget balance yet, so today a reversal only lowers spend for the period it is written in.
  - Which period does a reversal belong to: the month of cancellation (current build) or the month of the charge? A cancel in a later month shows negative spend in that month.
  - Can the People team cancel outside the window? Still open (section 6). Current build: no, for anyone.
  - Is a second cancel a 200 (current build) or a 409? Confirm the 200.

### C. Budget ledger

- **What it does.** A `ledger_entries` table holds `id`, `team`, `office`, `order_id`, `amount` (integer cents, signed), `kind` (`charge` or `reversal`), `created_at` and `idempotency_key` (unique). A non-flagged order writes one charge per order line, at unit cost times quantity. A flagged order writes its charges only when the People team approves it; a declined flagged order writes none. Cancelling writes the reversals (section B). `GET /api/admin/spend` sums the ledger by team for the month or year: charges minus reversals, since reversals are stored negative. The response shape is unchanged, and the month-over-month figure reads the same ledger.
- **Why.** Owner's instruction: spend should come from the record of money committed, not from order status. Then a cancelled order drops out of spend, and a flagged order counts only once the People team has approved it (first-principles.md section 6: flags are the People team's decision; section 7: spend and any increase must be explained).
- **Payments analogy.** A budget ledger built like a payment processor's balance transactions: entries are added, never edited, and the balance is the sum of the entries.
- **Open questions.**
  - Flagged orders: charged at approval (current build) or held at placement? Approval can fall in a later month than placement.
  - Grain of the charge: one entry per order line at unit cost times quantity (current build). Confirm this, not one entry per unit.
  - Team and office come from the order's sender snapshot, as spend already did. This does not settle the open question in section 11 (sender's team or requester's team).
  - Existing databases: the ledger starts with this change. Orders placed before it have no entries, so their spend is not in the totals. There is no backfill; `python seed.py --reset` rebuilds the demo data with entries.
