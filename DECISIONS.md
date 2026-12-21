# Decisions

Every rule in this build, where it comes from, and what still needs confirming.

**Source keys**
- **FP §n**: `docs/first-principles.md` in the people-ops case study, section n.
- **Brief**: the build brief for this backend (phase one scope, API list, roles, flag default).
- **Design v3**: the Blob design record `d_36bf8a4c30df4df85fc9` ("Cognition merch store: desktop design (v3, Cognition items)"), artboards 1 Home, 2 Shop by category, 3 Product page, 4 Checkout, 5 Customer gifting, 6 Order and help, 7 People team admin, 9 People team office batch order. Since 18 Dec 2026 every page follows v3; see the last two sections.
- **Design v4**: the earlier Blob design record `d_f72bf8c2fe6aea96b4c0` ("Cognition merch store: desktop design (v4)"), screens 1 to 12. Its screen numbers are kept in the citations below, because they are the source of those rules.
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
| Date needed must allow the ship window: processing + restock + transit + buffer, which is 1 + 0 + 5 + 1 = 7 business days from today for an item in stock | Owner's answer 1 (17 Dec 2026), UPS timelines; owner's final round, section 24 item 3 (17 Dec 2026) | Earlier dates are refused, with the breakdown and the earliest date in the response. Standard orders are placed only for items in stock, so their restock is 0. Business days skip weekends and public holidays of the origin and the destination country (`services/business_days.py`). Settings: `PROCESSING_DAYS`, `TRANSIT_DAYS`, `SHIPPING_BUFFER_DAYS`, `ORIGIN_COUNTRY`. The destination is the recipient's `country` (ISO code, blank means the origin). |
| The system sets ship-by = date needed minus 7 business days (same window) | Owner's answer 1; FP §11 (shipping) | The schedule is recorded only. No carrier or warehouse pick job is created. |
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
- A flagged order is saved with status `flagged`, and its stock is reserved. The flag goes to the People team queue with purpose, date needed, location, headcount and the ordering team. It names the team, not the person. The team's manager is asked to follow up (`flag_follow_up`, by email); if the team has no manager on record, the People team queue gets a note instead. *Source: Brief; FP §6; owner's answer 8.*
- The People team decides: approve places the order and sends receipts; decline releases its stock and notifies the ordering team's manager. The person who ordered is not contacted directly (owner's answer 8). No Slack message is sent. *Source: FP §6; Brief; owner's answer 8.*
- **TO CONFIRM:** receipts being sent on approval rather than at submission (ours). Because the orderer gets no decline notice, they learn of a decline only through their manager.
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
| A blank tracking number becoming a number is the first tracking update: emails go to sender and recipient | FP §14 (rule 3) | Section M. |
| A new tracking number on an order that already has one: nothing sent to sender or recipient; the order keeps its number; a reconciliation item goes to the People team and the warehouse; a person approves before any email | FP §14 (rule 4; the owner's rule of 17 Dec 2026) | Phase one. Section M. The phase two note is in section M. |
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

> **Superseded in part on 17 Dec 2026 (onboarding).** The batch now reads the `employees` table, not the person-reference CSV. See "Added 17 Dec 2026 (onboarding)", rules E and K. The bullets below describe the earlier build.

- Pre-filled counts by item and size for an office, from an imported sizes CSV. *Source: FP §8; Brief (model as an import from CSV).*
- Each import records its SHA-256 and the headcount date. A batch records which import it used. *Source: FP §8 (conflict: "record the sheet version it was built from").*
- Stale headcount: older than 30 days is flagged, with the message from FP §8. **TO CONFIRM:** the 30-day threshold (env `STALE_HEADCOUNT_DAYS`).
- Totals: one row per item, plus a total row by size and overall. *Source: FP §10 (batch totals).*
- Personal data: each size row holds an opaque person reference, never a name. The batch endpoint is People team only. *Source: FP §8 (conflict: personal data needs access limits).* **TO CONFIRM:** retention period, and the onboarding notice.
- **Not built:** the People team's confirm-and-send step. FP §8 wants a person to confirm each batch before the vendor sees it, at least in phase one. Nothing is sent to the vendor here.
- The sizes sheet is taken as a CSV export. The Excel and Apps Script side is not built. *Source: FP §8; Brief.*

## 10. Warehouse

- The webhook (`POST /api/webhooks/warehouse`) needs the header `X-Warehouse-Secret`, compared in constant time. With no secret configured it refuses every call (503). *Source: Brief.*
- Stock events set on-hand and lead time. Each is kept in `warehouse_events`. Tracking events set the tracking number and status. A different tracking number on an order that already has one is held for the People team (section M).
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

- **What it does.** A warehouse event (`tracking` or `stock`) may carry an `event_id`. The first time an ID arrives, the event is processed and the ID is stored in `webhook_events`, whose `event_id` is unique. The ID is written in the same transaction as the event's effects. A repeat of the ID with identical details returns 200 with `{"result": "duplicate"}` and changes nothing: no tracking email, no stock change, no second outbox row. (Changed 17 Dec, section M: a repeat with different details is refused with 409, not answered "already processed".) A failed event (unknown order, or an order that cannot take tracking) is rolled back with its ID, so the warehouse can retry it.
- **Why.** Owner's instruction: a repeated warehouse message must not send a second tracking email or change stock again. Repeat emails are confusion the People team has to answer (first-principles.md section 7, "confusion and troubleshooting").
- **Payments analogy.** Idempotent webhook handling, as in Stripe's event IDs: the receiver records each event ID it has handled, acknowledges a repeat, and does not act on it again.
- **Open questions.**
  - Should `event_id` be required? It is optional here, so existing callers and tests keep working. An event without an ID keeps the older rule: a tracking number already on the order sends nothing new.
  - How long to keep `webhook_events` rows (retention period). Not set.
  - A repeated ID with a different body is answered "already processed" and ignored. Should it be refused with 409 instead, so a warehouse fault shows? **Answered 17 Dec (section M, rule 2): refused with 409, and a reconciliation item is opened.**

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

- **What it does.** A `ledger_entries` table holds `id`, `team`, `office`, `order_id`, `amount` (integer cents, signed), `kind` (`charge` or `reversal`), `created_at` and `idempotency_key` (unique). A non-flagged order writes one charge per order line, at unit cost times quantity. A flagged order writes its charges only when the People team approves it; a declined flagged order writes none. Cancelling writes the reversals (section B). `GET /api/admin/spend` sums the ledger by team for the month or year: charges minus reversals, since reversals are stored negative. The response shape is unchanged, and the month-over-month figure reads the same ledger. Each entry also carries a `funding` (`company` for starter kits, `team` otherwise); `GET /api/admin/spend/funding` splits the total by it (owner's answer 3).
- **Why.** Owner's instruction: spend should come from the record of money committed, not from order status. Then a cancelled order drops out of spend, and a flagged order counts only once the People team has approved it (first-principles.md section 6: flags are the People team's decision; section 7: spend and any increase must be explained).
- **Payments analogy.** A budget ledger built like a payment processor's balance transactions: entries are added, never edited, and the balance is the sum of the entries.
- **Open questions.**
  - Flagged orders: charged at approval (current build) or held at placement? Approval can fall in a later month than placement.
  - Grain of the charge: one entry per order line at unit cost times quantity (current build). Confirm this, not one entry per unit.
  - Team and office come from the order's sender snapshot, as spend already did. This does not settle the open question in section 11 (sender's team or requester's team).
  - Existing databases: the ledger starts with this change. Orders placed before it have no entries, so their spend is not in the totals. There is no backfill; `python seed.py --reset` rebuilds the demo data with entries.


## Added 17 Dec 2026 (onboarding)

The owner's instruction of 17 Dec 2026 set these rules. Each one states what it does, the reason, its source, and what is still open. The owner's words are paraphrased where noted: "work back from start date to latest ship date; if the office holds the kit, assemble on site and ping the People team; check-off marks the onboarding to-do appropriately onboarded." The sizes-sheet and headcount rules come from `docs/first-principles.md` section 8, and the approval rule from section 9.

**Sources:** **Owner 17 Dec** = the instruction above. **FP §n** = `docs/first-principles.md`, section n. **Ours** = a choice made while building, where no source decides it. Every open point is marked **TO CONFIRM**.

**Repository note.** The owner's instruction refers to "the existing kit definition", but this repository has none. The kit contents below are the build's own. **TO CONFIRM** the kit contents and colours before any real kit is drafted.

### D. Onboarding webhook and employee record

- **What it does.** `POST /api/webhooks/onboarding` takes one onboarding event: `event_id`, `employee_id`, `name`, `email`, `office` (the HR office), `home_office` (the sign-up's answer; optional, see rule F), `start_date`, `sizes` (`t_shirt`, `hoodie`) and `consent`. Every event stores the employee (the `employees` table) and an onboarding to-do (`onboarding_todos`). The event is idempotent on `event_id`: a repeat changes nothing and returns `already_processed`. The claim uses the same `webhook_events` mechanism as the warehouse webhook (`services/webhooks.py`, `process_once`). A refused event (bad size, unknown office, missing consent) is rejected before it is claimed, so the sender can resend it.
- **Consent off.** The employee and the to-do are stored. Sizes are not stored (any existing sizes are cleared), and no kit is drafted. **Owner 17 Dec**: "store the employee and onboarding task, but do NOT store sizes and do NOT draft any kit."
- **Consent on.** Sizes are stored in `employees` and a starter kit is drafted (rule F). **Owner 17 Dec**: "With consent: store sizes in the sizes sheet." The sizes sheet is the `employees` table (rule E).
- **Why.** Owner 17 Dec, on consent. FP §8: "a note in onboarding that sizes are collected and used for merch." Sizes are personal data, so they are kept only with consent.
- **Ours.** The webhook is authenticated by `X-Onboarding-Secret` (env `ONBOARDING_WEBHOOK_SECRET`). With no secret set, every call is refused (503). The brief did not say how the HR system signs its calls.
- **Ours.** Event IDs share one `webhook_events` table, so an onboarding ID must not equal a warehouse ID. The two senders' ID formats are not checked against each other.
- **Source.** Owner 17 Dec; FP §8; the claim mechanism is the warehouse webhook's (section A of this file).
- **TO CONFIRM.**
  - What the HR system sends as `event_id`, and whether it can collide with the warehouse's IDs.
  - How the HR system authenticates (the header secret is our stub).
  - Whether consent with a blank hoodie size should be refused (the build requires both sizes when consent is on).

### E. Sizes sheet (stub) and the employees table

- **What it does.** `POST /api/admin/sizes/import` (People team only) takes the sheet as CSV text in the body. The header is `employee_id, name, office, team, role, t_shirt_size, hoodie_size, consent, updated_on`. It writes `employees` and records one `size_imports` row per distinct file (its SHA-256 and headcount date). Rules: all rows are checked first, and one bad row imports nothing; a file already imported changes nothing; a row whose `updated_on` is older than the stored record is skipped (the newer record wins); `consent` false stores no sizes and counts the withheld ones; a consent turned off in the sheet declines that person's open kit (rule F).
- **Stub.** The real sheet is an Excel workbook. An Apps Script or Power Query export would POST its CSV to this same endpoint. The sample file is `data/sizes_sheet.csv` (12 invented rows, six in San Francisco dated July 2026 and six in London dated December 2026). The old `data/sample_sizes.csv` (person references, per-item rows) is removed. `seed.py` imports the sample.
- **Why.** Owner 17 Dec: "Add an importer… reads the CSV into an employees table. The onboarding webhook also upserts to that table." FP §8: the sheet is the source for pre-filling a batch; onboarding writes to it, and the batch reads it.
- **Ours.** The newer-record-wins rule, so a stale sheet cannot overwrite a fresher onboarding event.
- **Ours.** The `employees` table holds names, because the People team's full view needs them. The batch and headcount views carry no names.
- **TO CONFIRM.**
  - Whether the newer-record-wins rule is right.
  - Whether one sheet covers every office, or each office sends its own file (the batch reports the latest import overall).
  - Whether a person missing from a later sheet should be removed. The build leaves them in place.
  - Resolved (owner's answer 6, 17 Dec 2026): sizes are kept for ever, and a row missing from a later sheet is never deleted. The newer-record-wins rule stays.

### F. Starter kit draft, the two fulfilment branches, and approval

- **What it does.** With consent, the webhook drafts one standard order with `kind = starter_kit` and status `draft_pending_approval`. It holds one T-shirt and one Hoodie in the employee's sizes (Black), and one Drink bottle (Steel). It reserves no stock, writes no ledger entry and sends no receipt until the People team approves. The kit goes to the **home office** (`home_office` on the event, the sign-up's answer, stored as `kit_office_id`). The HR `office` is kept on the employee. The branch is decided at drafting:
  - **No home office.** Owner's answer, 17 Dec 2026 (section 24, item 1): do not guess. The sign-up gives no home office, so no kit is drafted. The People team gets one task, "Confirm home office for <HR id>", and one queue message (`home_office_missing`) with a note. An open draft already made is left as it was. A later event with a home office drafts the kit and clears the task. An unknown home office name is refused with 422, before the event is claimed.
  - **On site.** If the home office holds the whole kit in stock (`office_stock`, available at least one of each SKU), the kit is assembled there. The draft gets one task, "Assemble onboarding kit on site, office X, by <start_date>", and one ping to the People team (an outbox row on the people_team channel). No ship-by date is set.
  - **Ship.** Otherwise the draft gets one task, "Ship kit by <date>", and that date is its ship-by (rule G).
- **Approval.** `POST /api/admin/starter-kits/{id}/approve` (People team only). It checks stock (the office for on-site, the warehouse for ship), reserves it, sets the status to `placed` and writes the ledger charges with the existing ledger rules (one charge per line, unit cost times quantity). Nothing ships until the task is checked off. **Owner 17 Dec**: "When the People team approves the draft kit, write the ledger charge."
- **Override, not decline.** `POST /api/admin/starter-kits/{id}/override` (People team only). **Owner's decision, 17 Dec 2026 (section 24, item 2):** the People team can override a draft kit but cannot decline it, so the decline endpoint and its request body are removed. The override changes the kit's `office`, its `fulfilment` (`on_site` or `ship`) or its `ship_by` date, and takes a required `note`. Only what is sent changes, and at least one change is needed. An office change with no fulfilment named runs the branch rule for the new office. An on-site kit has no ship-by, so a ship-by with on-site is refused. Each override is appended to the order's `override_log` (note, who, when, and each change as from and to), and the People team sees it on the order. The kit stays a draft and stays approvable: approval checks stock at the kit's office again. Only a draft can be overridden; an approved kit already holds stock and charges. A ship-by set by hand is kept through approval (`ship_by_overridden`). A consent withdrawal still declines an open draft: that is the system acting on the employee's consent, not a People team decision. Ours: a later event that changes the start date, home office or sizes after an override rebuilds the draft from the event, clears the override's effect, and queues a `kit_override_reset` note. A repeat event that changes none of those leaves the override alone.
- **Why.** Owner 17 Dec: "No charge and no shipment until the People team approves." FP §9: "Draft orders created from an insight go to the People team for approval before they reach the vendor. Nothing is sent automatically." The same rule is applied to kits.
- **Ours.** The kit is not reserved at draft time, because a draft may be declined. A kit line that is out of stock at approval blocks it (409): "SKU (product colour size) is out of stock, so this kit cannot be approved yet." No substitutes in phase one (owner's answer 5); phase two is under consideration.
- **Ours.** A kit drafted on site is not sent to the warehouse demand snapshot, because it never ships from the warehouse (`services/warehouse.py`). A kit cancelled after approval gives back its office stock or its warehouse stock, whichever it reserved.
- **Ours.** `kind`, `employee_id`, `fulfilment`, `approved_by_id` and `approved_at` are new columns on the order. `placed_by_id` is now nullable, because the webhook places the draft, not a signed-in person. Only the People team can see a kit. Final round (17 Dec 2026): `kit_office_id`, `ship_by_overridden`, `ship_window` and `override_log` are new nullable columns on the order.
- **TO CONFIRM.**
  - The kit contents and colours (see the repository note above). The hoodie colour is Black by default.
  - Resolved (owner's answer 3, 17 Dec 2026): kits are paid from the company budget, and attributed to the People team for onboarding kits. Any other kit is attributed to the team that ordered it. The ledger keeps the funding on each entry.
  - Whether approval should block on out-of-stock lines, or let the People team pick a substitute.
  - Whether the office stock should be reserved at approval, or checked once at drafting. The build reserves at approval.
  - The recipient of a shipped kit. The event has no address, so the draft says "To confirm with the new starter". Where the address comes from is open.
  - Whether the starter gets a receipt on approval. The build sends none.
  - Whether an override should be allowed after approval (for example, to move a ship-by date). The build allows it on drafts only.
  - Whether a start-date change after an override should keep the override rather than reset it. The build resets it and queues a note (see above).
  - Whether a kit can be cancelled after its 5-minute window. The build's cut-off is blank, so after five minutes no cancel is possible.

### G. Ship-by from the start date

- **What it does.** For a shipped kit: ship-by = start date minus the kit's window, counted in business days. The window is **processing (1) + restock lead time + transit (5) + buffer (1)**. Owner's decision, 17 Dec 2026 (section 24, item 3): the restock time is added to transit, not compared with it (the earlier rule took the longer of the two). The restock lead time is the warehouse's figure for the kit's slowest item, kept as given, and 0 when the item is in stock. So 7 business days when every SKU is in stock, 28 for a 21-day restock, and 10 for a restock of 3 (owner's example: restock 3, transit 5, processing 1, buffer 1). Business days skip weekends and public holidays of the origin country and the destination country (the home office's country, for a kit). The restock lead time is asked of the warehouse API when the kit is drafted, and again at approval. It is never read from a figure stored in the database (owner's answer 2). The window's breakdown is returned on the kit as `ship_window`: `processing_days`, `restock_days`, `transit_days`, `buffer_days`, `total_business_days`. Example: start Mon 11 Jan 2027, all SKUs in stock: ship-by Wed 30 Dec 2026, because New Year's Day is skipped. A 21-day restock from the same start gives Fri 27 Nov 2026 with origin US and destination GB (28 business days). `tests/test_onboarding.py` and `tests/test_ship_window.py` check these dates.
- **Why.** Owner's answers 1 and 2 (17 Dec 2026), and the final round's item 3 (section 24): the restock time is added to transit. Owner 17 Dec: "work back from start date to latest ship date." UPS timelines: Ground domestic 1 to 5 business days, Worldwide Expedited customs-cleared 2 to 5 business days. Processing 1 business day is our reading of "pickup in time for that day's processing"; the owner approved the UPS values as proposed, with holidays counted.
- **Source.** Owner's answers 1 and 2; `services/shipping.py` (`kit_ship_by`, `ship_window_days`); `services/business_days.py`.
- **Ours.** A kit's restock time is the longest of its items' figures, since the kit waits for its slowest item. The owner's decision does not say this in terms. A SKU the warehouse API has no figure for blocks approval and says so (owner's answer 2). The kit is still drafted, so the People team can see it. With no figure, the draft's ship window is shown as not known rather than invented.
- **TO CONFIRM.**
  - Whether the warehouse API's lead times are business days or calendar days. The build treats them as business days.
  - Whether a shipped kit that is approved late can still meet its ship-by. Nothing blocks it. Approval recomputes the ship-by from the API's figures at that moment.
  - Resolved in part (section 24, item 1): the destination for a kit is the home office's country, from the sign-up. A starter who is travelling in another country is still not covered, since the event has no address; Owner's answer 1 names staff travel to Korea and Australia.

### H. Check-off and the onboarding to-do

- **What it does.** `POST /api/admin/tasks/{id}/check-off` (People team only) closes a People team task. Checking off a kit task (assemble or ship) sets its onboarding to-do to `appropriately_onboarded`. `POST /api/admin/onboarding/{id}/check-off` closes the to-do directly, for an employee with no kit. A kit task cannot be checked off before its kit is approved (409). The to-do cannot be checked off while its kit task is open, or while its kit is still a draft (409).
- **Why.** Owner 17 Dec: "when they check off the task, mark the onboarding to-do 'appropriately_onboarded'."
- **Ours.** The two check-off paths and their 409 guards. The owner's wording names only the kit task.
- **TO CONFIRM.** Who may check off: the People team only in the build. Whether a manager should be able to check off a task for their own team.

### I. Consent withdrawal and a changed start date

- **Withdrawal.** When consent is turned off (by a later event or a sheet row), the employee's sizes are cleared, and an unapproved draft is declined with its open tasks cancelled. An approved kit is left as it is. **TO CONFIRM** what happens to an approved kit once consent is withdrawn.
- **Start date changed.** A later event with a different start date rebuilds the open draft: its ship-by or on-site task is recalculated, and the old task is cancelled. An approved kit is not changed. **TO CONFIRM** what the People team should do with an approved kit whose start date moves.
- **Why.** Owner 17 Dec asks for consent to be recorded and revoked and for a kit to follow the start date. FP §10 step 4 says the orderer never picks a ship date, so the system must follow the start date.
- **TO CONFIRM.** How consent is recorded: today it is a `consent` field on the event or sheet row. The build keeps no record of who gave it, when, or where, and no separate revocation endpoint exists.

### J. Who sees what (roles)

| Role | Can see | Endpoint |
|---|---|---|
| People team | every employee row, with names and sizes | `GET /api/admin/employees` |
| People team | the office batch, the sizes sheet import, the onboarding list, kit decisions, check-offs, the tasks list | `GET /api/admin/batch`, `POST /api/admin/sizes/import`, `GET /api/admin/onboarding`, the starter-kit and task endpoints |
| Manager | headcount and counts by size for their own team. No names, emails or ids | `GET /api/admin/headcount` (their team only) |
| Member | their own sizes only. Nobody else's row can be requested | `GET /api/me/sizes` |

- **Why.** Owner 17 Dec: "People team sees all employees and sizes and can run the batch and check-offs; managers see headcount and counts by size for their own team but not names; members see only their own sizes." FP §8: "Sizes must not be visible to managers or other staff unless the owner decides so."
- **Ours.** A member finds their row by matching the signed-in email to `employees.email`. The sheet has no email column, so a sheet row is linked to a member only once an onboarding event has supplied the email. The demo seed links `E-1001` to `member@example.com`; that link is seed-only.
- **Ours.** The existing role model (`deps.py`, `require_roles`) enforces this. Tests cover each role.
- **TO CONFIRM.**
  - Whether managers should see names. The build says no. FP §8 leaves the owner to decide.
  - How a sheet row is linked to a member when the sheet has no email (the sheet has no email column, and the owner's column list does not include one).

### K. Office batch, rebuilt on employees

- **What it does.** `GET /api/admin/batch?office=…` (People team only) now pre-fills its counts from `employees`. Sizes count only for employees with consent. It still shows the headcount date (the latest `updated_on` for that office), flags a stale date (over 30 days, the existing message), and gives the itemised counts and a total. Items are T-shirt and Hoodie only, because the sample sheet has no Crew neck column.
- **Response changes.** The keys are unchanged, with three changes. `source` is now the latest sheet import (`import_id`, `sha256`, `source_name`, `imported_at`), or null if no sheet has been imported. A new `headcount` object gives `employees` and `consented`. The "no data" `message` now reads "No employees are recorded for this office yet." `headcount_age_days` is null when there are no employees.
- **Why.** Owner 17 Dec: "pre-fill counts from the employees table for the chosen office (sizes only for consented employees), show the headcount-last-confirmed date, flag staleness (> 30 days), and show itemised and total counts."
- **Ours.** Onboarding events set `updated_on` to the day they are received, so a new starter moves the office's headcount date forward. That is how a stale batch is refreshed without a new sheet. **TO CONFIRM.**
- **Test changes.** The batch tests (`tests/test_batch.py`) were rewritten onto the employees source in the same commit. Ten existing test names were kept, two of them reworded (the duplicate-row and no-data tests), two new ones added. The Crew neck expectation was dropped, since the sample sheet has no Crew neck. Every other existing test is unchanged; `conftest.py` and `support.py` only gained the onboarding secret and an event builder.
- **TO CONFIRM.** Whether the batch should show employees without consent in the headcount (the build counts them there but not in sizes).

### L. Limits of this build

- **Schema.** New tables and columns are created on startup, but existing columns are not altered. A database created before this commit needs `python seed.py --reset`.
- **Stubs.** The sizes sheet (rule E), office stock (sample data), the HR webhook sender (rule D), the demo member link (rule J), and the outbox (email, SMS and the People team queue are recorded, not sent).
- **Not built.** No scheduler; no carrier or pick job; no Excel workbook or Apps Script; no real HR connection; no receipt to the starter; no deletion of leavers (rule E).

### M. Warehouse update rules (section 14)

**Source.** The owner's rule of 17 Dec 2026, `docs/first-principles.md` section 14 in the people-ops case study. Each rule below cites it.

- **What it does.** A warehouse event with an `event_id` is judged against the first event with that ID:
  - **Rule 1, same ID and identical details.** 200, `{"result": "duplicate"}`. Nothing is sent, nothing changes, and no claim row is added.
  - **Rule 2, same ID and different details.** 409, `{"result": "conflict", "reconciliation_id": N}`. Nothing is applied. A reconciliation item (`event_conflict`) is opened for the People team and the warehouse. Stock events follow the same rule.
  - **Rule 3, blank tracking number becomes a number.** The normal first update: `tracking_recorded`, with one email each to the sender and the recipient.
  - **Rule 4, same order, a new tracking number replacing one.** 200, `{"result": "tracking_flagged", "messages_recorded": 0, "reconciliation_id": N}`. No email to the sender or the recipient, and the order keeps its old number. A reconciliation item (`tracking_replaced`) holds the new number, its carrier and the previous number. The same replacement arriving again reuses the open item.
  - **Rule 5, phase one.** Every item is recorded twice in the outbox, on the `people_team` channel and on the `warehouse` channel, as flags are. The People team lists open items with `GET /api/admin/reconciliations` and decides with `POST /api/admin/reconciliations/{id}/decide`. **Approve** on a tracking item sets the order's number and carrier and sends the two tracking emails. **Decline** closes it and sends nothing. An approval is refused when the order's number has changed since the item was opened, and a conflicting event can never be approved.
- **Why.** Owner (section 14): tracking numbers should not reach people twice or change without someone accountable seeing it. A changed number on the same order is a warehouse error to reconcile.
- **Schema change, on startup, nothing dropped.**
  1. New table `reconciliation_items`, created by `create_all`.
  2. New nullable column `webhook_events.payload_hash` (sha256 of the event's details, without its ID). `init_db` adds it to the existing table and leaves every row alone. Claims made before this change have no hash, so a repeat of one of them is answered `duplicate` and is not checked for a conflict. No `seed.py --reset` is needed.
  3. Onboarding events keep `already_processed` and have no details check. Their claims also have no hash.
- **Ours.** Choices made while building, where the rule is silent:
  - Rule 4 does not write the new number to the order. The number waits on the item, so the sender and the recipient see no change until approval.
  - Rule 2 returns 409 to the warehouse, because the rule says the backend refuses the update.
  - Rule 4 returns 200, because the rule names no status code. The warehouse does not retry it.
  - A flag is a reconciliation item, not a `flags` row. A flag's decision only accepts flagged orders, and a shipped order is not flagged.
  - The Slack path is recorded, not sent: the People team's queue is an outbox row, the same as flags. The decision is the endpoint above, and no Slack message is sent.
- **TO CONFIRM.**
  - How the People team's Slack message is posted, and whether approval happens in Slack or in the endpoint. Today the queue is recorded and the endpoint decides.
  - Whether a rule 2 conflict should return 409 to the warehouse (built) or 200 with the item only.
  - Whether a rule 4 approval should also replace the carrier (built) or keep the original carrier.
  - Whether a claim with no stored hash should be treated as a duplicate (built) or refused with 409 when its details cannot be checked.
  - Retention for `reconciliation_items` and `webhook_events` (not set).

#### Phase two design note (not built)

Phase two is the step the owner's rule names after trust is earned: the warehouse and the People team are copied automatically, without a person approving first. This build does not do it. The design, for the owner to approve before anyone builds it:

- **Reading to confirm.** Phase two sends the replacement tracking emails to the sender and the recipient without approval, and copies the warehouse and the People team on each one. Phase one holds those emails until a person approves them.
- **Where it changes.** One place. In `services/reconciliation.py`, `open_tracking_change` would call the same approval step that `decide` runs now, with the system as the decider, and send the copies on the `warehouse` and `people_team` channels. The webhook, the outbox and the rule 1 to 3 handling stay as they are.
- **Trigger.** The owner's decision. The evidence is the phase one record: how often the People team approved a held replacement, and how often the held replacement turned out to be a real change. Period not set (first-principles.md section 20, trade-off 10).
- **Until then.** Every replacement waits in the People team's queue, and the decision is the endpoint above.


## Owner's answers, 17 Dec 2026 (round two)

The owner answered the open decisions on 17 Dec 2026. Each answer is recorded here with where it is applied. Items the owner did not answer keep their recommended defaults.

| # | Answer | Applied in |
|---|---|---|
| 1 | Ship-by counts business days, with public holidays of the origin and the destination country. UPS values approved: processing 1, transit 5, buffer 1. | `services/business_days.py`, `services/shipping.py`; section 3 and rule G |
| 2 | Restock lead time comes from the warehouse API, not a manual figure kept in the store. No figure from the API: the item cannot be approved, and the reason is said. | `services/onboarding.py` (`restock_lead_times`, approval); `services/warehouse.py` (`STUB_LEAD_TIMES` is stub data only) |
| 3 | Kits are paid from the company budget. For reporting, an onboarding kit is attributed to the People team; any other kit to the team that ordered it. | `services/ledger.py` (`funding`), `GET /api/admin/spend/funding`; ledger section C |
| 4 | Kit labels and contents do not matter yet. Keep the placeholder contents. | rule F (placeholder kept); no change |
| 5 | Out of stock at approval: block with a clear message. No substitutes in phase one (phase two under consideration). | rule F, approval message |
| 6 | Sizes are kept forever. No retention rule removes a leaver's sizes. Rows missing from a later sheet are not deleted. The newer-record-wins rule stays. | rule E; test `test_a_later_sheet_that_leaves_someone_out_keeps_their_row_and_sizes` |
| 7 | Managers see counts only, no names. Already the build. | rule J; no change |
| 8 | A flag names the ordering team. The People team asks that team's manager to follow up. The person who ordered is not contacted directly. | `services/flags.py` (`notify_team_manager`); section 5 |

**Still open, recommended defaults kept until the owner says otherwise:**

- Receipt on approval: none is sent.
- Starter kit shipping address: "To confirm with the new starter".
- Consent is recorded as a plain field on the event or sheet row, with no log of who gave it or when.
- One sheet for all offices.
- The headcount date is reset by an onboarding event.
- The onboarding panel on screen 12 of the design is not drawn yet.

**Ours, from answer 8:** a flag notice now goes to the manager (`flag_follow_up`, or `flag_no_manager` to the People team queue when none is on record). Before this change, the decline notice went to the orderer. It now goes to the manager as `flag_declined`. The orderer hears of a decline only through the manager.


## Owner's decisions, final round (17 Dec 2026)

First-principles.md section 24 holds the owner's wording. This table says where each decision is applied.

| # | Decision | Applied in |
|---|---|---|
| 1 | Home office. The sign-up gives the starter's home office; the kit ships there, and holidays and ship-by use that office's country. No home office: no draft, and the People team queue is told with a note. | `schemas.OnboardingEventIn.home_office`; `services/onboarding.py` (`_home_office`, `_flag_missing_home_office`, `_draft_kit`); rule D, rule F |
| 2 | The People team cannot decline a kit. It can override one: office, fulfilment or ship-by date, with a required note, recorded on the order. The kit stays approvable. The decline endpoint and `KitDeclineIn` are removed. | `POST /api/admin/starter-kits/{id}/override`; `services/onboarding.py` (`override_kit`); `Order.override_log`; rule F |
| 3 | The ship window is processing + restock lead time + transit + buffer, in business days, with holidays of the origin and the destination skipped. The restock time is added to transit, not compared with it. Lead time is kept as the warehouse reports it. | `services/shipping.py` (`ship_window_breakdown`, `kit_ship_by`); rule G; `tests/test_ship_window.py` |
| 3 (cont.) | The breakdown is returned wherever the window is shown: `processing_days`, `restock_days`, `transit_days`, `buffer_days`, `total_business_days`. | `ship_window` on the cart, an order, a too-soon rejection and a kit (`services/orders.py`, `services/onboarding.py`, `views.py`) |
| 4 | The checkout shows the window, combined and with its breakdown. | The cart response carries `ship_window`. The checkout page itself is not in this repository. |
| Docs | DECISIONS.md and README.md updated where they describe the kit rules, the decline endpoint and the ship window. | this file (section 3, rules D, F, G); `README.md` |

Not in the owner's list and kept as the build had it: a consent withdrawal still declines an open draft (the system acts on consent, not the People team). Kit contents are unchanged (section 22, item 5).


## Added 18 Dec 2026: demo front end and size pre-fill

- **Home follows v3** (`d_36bf8a4c30df4df85fc9`, artboard "1. Home"). The three kits are v3's names and contents. They are not the starter-kit rule, which is still "to confirm". "Order again" adds the kit's items to the basket and opens it (see 6A below).
- **Shared left menu.** Every page shows the v3 menu: wordmark, nav and the featured item, in Geist. Sign-out and the Help chat button stay on every page except Home. Product pages have no top bar: the owner's 4A decision (18 Dec) uses the sidebar on every page, although v3 artboard 3 draws a top bar.
- **Size pre-fill.** Size boxes start blank. A separate quantity field takes any total. From two up, the total spreads over the sizes in stock by the histogram below. One leaves the sizes blank. Editing a size sets the total to the sum. Typing a total spreads it again.
- **Rule.** Parts are rounded by largest remainder, so they add up exactly to the total. An out-of-stock size gets nothing, and its share goes to the others. If stock cannot cover the total, the page says how many fit.
- **Histogram. This is our assumption, not measured data.** It is built for a population of mostly engineers, who skew smaller: M and L carry most of an order, S and XL a few, and XS and XXL the fewest. Replace it with measured sizing data before any real use.

| Size | Share |
|---|---|
| XS | 5% |
| S | 15% |
| M | 30% |
| L | 27% |
| XL | 18% |
| XXL | 5% |

- **Placeholders (changed 18 Dec 2026, see 4A).** "Photo to come" is gone. Each product shows the placeholder art already in the demo, the grey tile with its name, until the owner uploads photos. The product description is blank (it was "Sample description: replace with final copy."), and the product page shows no description line until the owner supplies copy.
- **Order again (changed 18 Dec 2026, see 6A).** The Home kit buttons are no longer a stub. They add the kit's items to the basket.

## Owner's decisions, 18 Dec 2026 (demo front end and docs)

The owner's decisions for this round. Each row says where it is applied.

| # | Decision | Applied in |
|---|---|---|
| 3B | The Admin link stays visible on Home for managers and the People team. No change. | `web/app.js` (`decorateShell`), unchanged |
| 4A | Every page moves to the Home standard: the same left menu as Home (wordmark, nav order, featured item), the same type scale and spacing, no "Photo to come" or "Sample description" text, and the placeholder art already in the demo for photos. Checked in a browser at 1440 by 900 against the v3 artboards. | `web/style.css` (the `.v3` rules, scoped to every page); `web/app.js` (product, cart, collection, gifting, order, orders, help and admin markup); `seed.py` (blank product description). See the 4A notes below. |
| 5A | README.md and DECISIONS.md describe design v3 (`d_36bf8a4c30df4df85fc9`) rather than v4. The starter kit contents are stated as v3 shows them: Conference kit, Campus recruiting kit, New starter kit. The duplicate "Code layout" heading in README is removed. Every source citation is kept. | `README.md`; this file |
| 6A | "Order again" on a Home kit card adds that kit's items to the cart (one cart per person) and opens the cart. It no longer says "not connected". | `web/app.js` (`HOME_KITS`, `kitLines`, `orderAgain`) |
| 7A | A flagged order's card shows "Message <team> manager", which prepares a Slack message to the manager of the team that ordered. It replaces "Slack orderer". The popup title and text match. The People team does not contact the orderer. | `web/app.js` (`pageAdmin`, flag cards) |
| 8A | The cart reminder is phase one: a Slack reminder before 5:00 PM local time, with "Don't remind me again" and "Yes, checkout". The demo sends nothing and shows a banner on the cart page, labelled "Demo: reminder sent by Slack in the live version". | `web/app.js` (`pageCart`); `docs/first-principles.md` section 11 (see the note on section 22 below) |

**4A, page by page (1440 by 900, checked in a browser against the v3 artboards).**
- *Home*: unchanged in layout; the scope of its styles moved from `.home` to `.v3`, so the same type, buttons, cards and tiles apply on every page.
- *Product* (artboard 3): the placeholder art on the left, with the product name; the SKU, name, colour pills, quantity, size table and "Add to basket" on the right. The line "You can order anything in stock..." from the artboard is the page's note. The layout is side by side, not a top bar: the owner's sidebar decision. The sidebar and the artboard's top bar differ; the sidebar wins.
- *Cart and checkout steps 1 to 4* (artboard 4 is a three-step checkout; the five steps stay): the same cards, inputs and buttons; the demo banner for 8A on the cart page. Recipient and date keep their fields and calendar.
- *Order placed and order page* (artboard 6): the same cards and tables; the cancel window, tracking, items, sender and recipient keep their order. Layout is one column, not the artboard's two.
- *Orders list*: the Home table style.
- *Collection pages* (artboard 2): the Home tiles, with the placeholder art and the stock pill.
- *Customer gifting* (artboard 5): the Home cards; the repeated "Kit n" eyebrow is removed, the heading stays.
- *Help* (artboard 6): the chat and the escalation button, in the same cards.
- *Admin* (artboards 7 and 9): the same cards and tables; the flag card's button is 7A.

**Open items, not decided.** The owner's pending answers, recorded as questions only. Nothing has been built or decided for them.
1. Preview visibility (owner's question 1, pending).
2. Sign-in and Help chat on Home (owner's question 2, pending).
9. Tracking heads-up phase (owner's question 9, pending).
10. Arrival email phase (owner's question 10, pending).
11. Who may approve a flagged order by reaction (owner's question 11, pending). Phase one: flagged orders go through with no approval step.
12. Ship to venue (owner's question 12, pending).

**Notes.**
- Section 22 of the first-principles document is not in this repository. This repository's `docs/first-principles.md` has sections 0 to 12. The phase-one cart reminder is recorded in its section 11 as the matching item, and the owner's section 22 item 11 needs the same wording in the case study's copy.
- The sample-data flags: the sample flag (MRC-2002, Recruiting) sends its follow-up to the Recruiting manager, and the People team queue receives the flag itself, as the phase-one rule sets. No sample flag is a People team follow-up, so no sample data changed for 7A.
- Data created before this change keeps the old description text. Run `python seed.py --reset` to clear it.

**Order history (owner's brief, 20 Dec 2026).**
- *Member page* (`web/order-history.html`, linked from Orders as "See order history"; no new sidebar item): the signed-in person's own orders from `GET /api/orders`, newest first. Columns: order, date placed, items and quantities, recipient, delivery window (ship by and needed by; "No ship date" when none is set), status. Rejected orders show too, as on the Orders page. "Order again" puts the order's items in the basket as the kit cards do: a line above what is in stock is cut to what is left, and a line with none left is left out. Empty state: "No past orders yet." with a link to the Shop.
- *Admin history* (People team only, on the Admin page): `GET /api/admin/orders` lists every order across the store, newest first, read-only. Same columns as the member page, plus who placed it (`placed_by`: name and email, null for a starter kit from onboarding) and the office or venue. A home delivery shows as "Home delivery", with no home address. Managers are refused (403), as with the other People team routes.
- *Not decided, for the owner:* whether managers should see the Admin history (the brief says People team only, so it is not built for them).

## Added 20 Dec 2026: demo screens and the substitute button

The owner's instruction of 20 Dec 2026: build the missing screens now, and the out-of-stock substitute button.

- **Pages** (each calls the existing endpoint, shows the seeded demo data, and links from the Admin page's "Pages" list for the roles allowed; My sizes is in the menu for employees):
  - Employee: `my-sizes.html` reads `GET /api/me/sizes`. Read only, the signed-in person's own row, with the note that sizes are kept and used for event merch.
  - Manager: `team.html` reads `GET /api/admin/headcount` (their team) and `GET /api/admin/flags?status=all` (their team's flags). Read only. Headcount and consented count only: no names, no size breakdown, no costs.
  - People team: `people-onboarding.html` (`GET /api/admin/onboarding`, check-off), `people-starter-kits.html` (`GET /api/orders?all=true` filtered to `kind = starter_kit`; Approve and Override with a required note; no decline), `people-tasks.html` (`GET /api/admin/tasks`, check-off), `people-sizes-import.html` (`POST /api/admin/sizes/import`; the bundled sample sheet is the default choice, a copy of `data/sizes_sheet.csv` at `web/assets/sizes_sheet_sample.csv`), `people-employees.html` (`GET /api/admin/employees`), `people-reconciliation.html` (`GET /api/admin/reconciliations`; Approve is offered only for a replaced tracking number, as the API allows, and Decline for both kinds).
- **Ours.** `GET /api/orders` now includes each order's `kind`, so the kit list can be filtered. A response key added, nothing removed.
- **Out of stock (owner's decision, 20 Dec 2026).** The product page's stock line reads "Out of stock", with a small "Find substitute" button. The lead-time text and the seeded "Suggested substitute" card are no longer shown on the product page; the API still returns `substitute_sku`. The button lists up to six in-stock items of the same kind, which is the same category (owner's decision A, 20 Dec 2026). Ranking: the same product's other in-stock colours in the same size first, then other products in the category in the same size, then the same product in another size, then other products in another size. Categories: tops (hoodie, crew neck, T-shirt), outerwear (puffer vest, puffer jacket), bags (tote bag, backpack), headwear, drinkware, plush. The rule is in web/substitutes.js and runs under Node in tests/test_substitutes.py. The popup says "Demo: substitute suggestions are a phase two feature." Nothing is added to the basket and nothing is substituted. The Admin stock table keeps its lead time, since it is the People team's view.
- **TO CONFIRM.**
  - Managers: the flags API still sends each flag's recipient location (city, type, address) with the order reference, as it did before this change. The Team page does not show it. Whether managers should receive the address at all is for the owner.
  - Managers: whether the headcount should show counts by size. The Team page shows headcount and consented count only.
  - "Same kind" for substitutes is now the category (owner's decision A, 20 Dec 2026). A hoodie and a crew neck share "tops", so they substitute both ways; a tote bag never matches a hoodie.

## Added 20 Dec 2026: approval links from the flag message (removed 21 Dec 2026)

The owner's instruction of 20 Dec 2026: the Slack Approve button may not handle clicks, so each flag message carries a link to an approval page on the store instead.

- **The link.** One per message: `<PUBLIC_BASE_URL>/approve.html?flag=<id>&token=<token>`. `PUBLIC_BASE_URL` defaults to the live demo. The token is an HMAC-SHA256 over the flag id, the approver's user id and the expiry, signed with `APPROVAL_LINK_SECRET` (the demo default is for the demo only). It expires 24 hours after the flag is opened. The link and the token carry no address (`app/services/approval.py`).
- **Who gets which link.** The manager of the ordering team gets a link bound to that manager, in the follow-up email. The People team queue gets a link bound to the first People team user by id. If the team has no manager, the fallback queue message gets the People team link. Other People team members cannot use that link (a link is for one person). *TO CONFIRM: whether any People team member should be able to approve from the queue link.*
- **Who may approve.** The person the link was sent to, and only if they are the manager of the ordering team or on the People team. Managers can now approve a flagged order by link. This goes beyond the People team approval in the admin page. *TO CONFIRM with the owner (this is the change to the pending question 11 above).*
- **What approval does.** It goes through the same path as the People team's approve: the order is placed, charged and receipted. The approval is recorded on the flag with the approver (`decided_by_id`) and the time (`decided_at`). A second approval is refused with who approved and when. A refused link says why: not valid, expired, sent to someone else, or not allowed for this order.
- **The approval page** (`web/approve.html`, routed in `web/app.js`) shows the event context: purpose, date needed, headcount, city, location type, ordering team, the breaches and the order's quantity. It never shows the recipient's address. A person who is not signed in is sent to sign-in and comes back to the link. The confirm step names the order and its quantity.
- **Endpoints.** `GET /api/flags/{id}/approval?token=` (what the page shows) and `POST /api/flags/{id}/approve-by-link` with `{"token": "..."}`. Both check the same things.
- **Not built.** No Slack button or message action. No email to the orderer on approval beyond the receipts the approval already sends. The link cannot be re-issued from the app; a new flag message gives a new link.

## Owner's decision, 21 Dec 2026: flags are for visibility, orders go through

The owner's decision: orders go through automatically. Large orders are flagged to the merch Slack channel for visibility only. There is no approval step. This replaces the People team's approve and decline on flags (section 5, and open question 11 on who may approve a flagged order) and the approval links of 20 Dec 2026, which are removed.

- **The order.** Every order is placed, charged and receipted when it is placed, including one over the flag threshold. Before this change a flagged order waited, unplaced and uncharged, for the People team's decision (`ORDER_FLAGGED`). Stock, the office rule and the cancel window are unchanged. Cancelling a flagged order works like any other cancel: its stock is released and its charge reversed. Its flag stays as it was, for visibility.
- **The flag.** A flag records the breach and the event context. Its status is `visibility`, and no one decides it. The People team's queue gets the notice (`flag`), and the ordering team's manager gets it by email (`flag_follow_up`, or `flag_follow_up_no_manager` to the queue when none is on record). The notice starts "Large order, flagged for visibility. No approval needed. The order has gone through." It carries the event context, names the team and not the person, and holds no street address and no approval link. It asks nobody to follow up.
- **Removed.** `POST /api/admin/flags/{id}/decide` and its request body, `FlagDecisionIn`. The approval link: `GET /api/flags/{id}/approval`, `POST /api/flags/{id}/approve-by-link`, the token helper (`app/services/approval.py`), `web/approve.html`, the `APPROVAL_LINK_SECRET` and `PUBLIC_BASE_URL` settings, and the "Message <team> manager" button on the People team's flag card. The flag decision columns (`decided_at`, `decided_by_id`, `decision_note`) are gone from the flag.
- **Kept.** `GET /api/admin/flags`: the People team sees every flag, and a manager sees only their own team's flags, with no address. The Team page and the People team's Admin page show each flag as "For visibility. No action needed."
- **Not built.** The merch Slack channel the owner named. No Slack message is sent in this build, so the flag reaches the People team's queue and the manager by email in the outbox, as before. Ours: when the channel is connected, the flag notice is the message to post.
- **Open.** The sample data's flag follow-up (7A, 18 Dec 2026) still routes to the team's manager, now for visibility only. Whether managers should keep the flag at all is for the owner.

## Added 21 Dec 2026: the flagged order's detail (read only)

- **The page.** Each flag on the Team page (managers) and the Admin page (People team) has a View order link to `admin-order.html?id=<order id>`. The flag carries its `order_id` (`GET /api/admin/flags`). The page is read only: no edit, no cancel, no approve.
- **The route.** `GET /api/admin/orders/{id}` (`app/routers/admin.py`, `admin_order_out` in `app/views.py`). The People team and managers may call it; members are refused (403). A manager is refused for an order from another team (403), and for an order of their own team sees the same fields without the recipient's street address (the key is left out).
- **What is shown.** Items and quantities, the ordering team, status, purpose, headcount, needed-by and ship-by dates, the orderer's name and email, the recipient's name, city, location type and street address, tracking, and the flag's breaches. The People team and the ordering team's manager see the orderer and the street address (owner's decision, 21 Dec 2026). The recipient's contact details and costs are not on this view.
- **Unchanged.** The flag notice text, which still holds no street address and no approval.

## Added 21 Dec 2026: the flag review rule (to confirm)

The owner's instruction of 21 Dec 2026: the People team reviews flags once a week, on Monday. A flag is marked as a problem by this rule. *TO CONFIRM.*

- **The rule.** A flag is a problem when the quantity is more than twice the last similar event's quantity. *TO CONFIRM.*
- **Not built.** The review and the problem mark. The Team and Admin pages list every flag and do not mark any as a problem. The Monday review is not scheduled.
