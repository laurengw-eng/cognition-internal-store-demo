# Cognition internal merch store: demo backend

**Live demo:** https://cognition-internal-store-demo.vercel.app (sign in with `people@example.com`, `manager@example.com` or `member@example.com`; the passcode is `000000`). This is a wireframe demo, not the company's website.

The Python backend for an internal merch store built for Cognition. Staff order merch for events, recruiting and marketing. The People team approves large orders and handles office batches. The goal of the website is self-sufficiency, with less friction and fewer mistakes.

This is a demo, built and iterated on for my portfolio. It shows the thinking behind the merch store: stock limits, the office rule, flags for large orders, the cancel window, tracking, the People team's view, and onboarding (starter kits and the sizes sheet). Stubs stand in for everything that touches another system.

- Rules and their sources: [DECISIONS.md](DECISIONS.md)
- Source of the rules: `docs/first-principles.md` in the people-ops case study (sections 6 to 11)
- Design: every page follows Blob design record `d_36bf8a4c30df4df85fc9`, "Cognition merch store: desktop design (v3, Cognition items)", at 1440 by 900. Artboards: 1 Home, 2 Shop by category, 3 Product page, 4 Checkout, 5 Customer gifting, 6 Order and help, 7 People team admin, 9 People team office batch order. The earlier record, v4 (`d_f72bf8c2fe6aea96b4c0`), is cited by its screen numbers where a rule comes from it.

No Stripe checkout is built. Orders go to team budgets, not cards.

## The case in brief

- **Problem.** Staff order merch for events, recruiting and marketing. Without a shared rule set, stock is wrong at checkout, large orders arrive unchecked, and the People team has no view of who orders what.
- **What the build shows.** The rules that fix that, as working code with tests: stock that holds at checkout, the office rule, flags for large orders, a cancel window, ship-by dates in business days, and onboarding for starter kits.
- **How the decisions were made.** Each rule cites its source in [DECISIONS.md](DECISIONS.md). Anything not yet confirmed is marked "to confirm".
- **What is real and what is not.** The rules and the API are real and tested (see Tests). Everything that would touch another system is a stub, listed under "What is stubbed". Payments are out of scope.
- **Screens added 20 Dec 2026.** My sizes (employee); Team (manager); the People team's Onboarding, Starter kits, Tasks, Sizes import, Employees and Reconciliation, linked from the Admin page. See DECISIONS.md, "Added 20 Dec 2026".
- **Front end.** A clickable demo in `web/`. Every page follows design v3: the same left menu as Home, the same type scale and spacing, and no placeholder copy. Photos are the placeholder art until the owner uploads more.
- **Still open.** The onboarding starter-kit rule, processing and transit days, and the managers' access level are to confirm. The owner's pending answers are listed as open items in [DECISIONS.md](DECISIONS.md).

## Clickable demo (web/)

The pages in `web/` are plain HTML, CSS and JavaScript with no build step. FastAPI serves them at `/` (the one change in `app/main.py`), and they call the same `/api` endpoints as the curl examples above. Backend and pages deploy as one project.

- Open `/`, then sign in on the mock sign-in page with `member@example.com`, `manager@example.com` or `people@example.com`. The second step accepts any six digits; nothing is checked.
- Every feature is clickable: the shop and its collections, the product page with stock messages, the five checkout steps (the office warning, the date calendar with the delivery window), orders and the order page, the help chat with its escalation button, Customer gifting (Kit 1 to 3), the People team admin (KPIs, flags, stock, the spend toggle, the office batch).
- Anything that would connect to Slack, the vendor or the headcount sheet opens a popup that says what the connected version would do. Nothing is sent. A flagged order's card has a "Message <team> manager" button, which prepares a Slack message to the manager of the team that ordered; the People team does not contact the orderer.
- The three kits on Home are v3's names and contents: **Conference kit** (Hoodie x 40, Crew neck x 60, Devin otter plush x 20, Drink bottle x 40), **Campus recruiting kit** (T-shirt x 120, Denim hat x 60) and **New starter kit** (T-shirt x 1, Hoodie x 1, Drink bottle x 1). "Order again" adds a kit's items to the one basket, sized as the product page spreads a quantity, then opens the basket. Lines above what is in stock are left out, and the basket shows what was added. These are not the onboarding starter-kit rule, which is still to confirm.
- The basket shows a demo banner, "Demo: reminder sent by Slack in the live version". It marks the phase-one cart reminder (Slack before 5:00 PM local time, with "Don't remind me again" and "Yes, checkout"). The demo sends nothing.
- Demo data resets on each deploy. The start command is:

```bash
python seed.py --reset && uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

Added for the demo: `GET /api/cart/{id}/window` (read-only). It gives the delivery window breakdown the checkout shows (processing, restock, transit, buffer, total business days) and the same earliest date that placing an order enforces.

## Stack

Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, SQLite, pytest. Exact versions are in `requirements.txt`.

## Run it

```bash
cd merch-backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env      # optional: the defaults work
python seed.py            # creates merch.db with the catalogue and sample data
uvicorn app.main:app --reload
```

A database made before the onboarding change needs `python seed.py --reset`. New tables are created on startup, but changed columns are not altered.

Open `http://127.0.0.1:8000/docs` for the interactive API. Use `python seed.py --reset` to start over.

### Demo sign-in

Every API call except `/healthz` and the two webhooks takes the header `X-User-Email`. The seeded users are:

| Email | Role | Team |
|---|---|---|
| `member@example.com` | member | Marketing |
| `manager@example.com` | manager | Recruiting |
| `people@example.com` | people_team | People |

```bash
curl -s -H "X-User-Email: member@example.com" http://127.0.0.1:8000/api/products
curl -s -H "X-User-Email: manager@example.com" http://127.0.0.1:8000/api/admin/stock
```

### Place an order

```bash
# 1. Cart
curl -s -X POST -H "X-User-Email: member@example.com" -H "Content-Type: application/json" \
  -d '{"lines":[{"sku":"CG-TEE-BLK-M","quantity":2}]}' http://127.0.0.1:8000/api/cart

# 2. Order (cart_id from step 1; the sender is pre-filled from the profile)
curl -s -X POST -H "X-User-Email: member@example.com" -H "Content-Type: application/json" \
  -d '{"cart_id":1,"recipient":{"name":"A Person","address":"1 Example St, Oakland, CA","city":"Oakland","location_type":"home","contact":"a@example.com","country":"US"},"date_needed":"2027-01-20"}' \
  http://127.0.0.1:8000/api/orders
```

## Tests

```bash
pytest
```

Each test uses its own in-memory database. 177 tests in all: the 152 from before, plus 25 for the owner's final round of 17 Dec 2026 (the home office, the override that replaces decline, and the ship window with its breakdown). The suite covers the stock limit, the office rule, the flag threshold, the cancel window, tracking emails through the outbox, batch totals and the stale-date flag, the stock sort and KPI roles, and the API basics. Added 17 Dec 2026: webhook idempotency, the budget ledger with refund on cancel, the onboarding webhook, starter kits (both branches, approval, check-off), the sizes import, and each role's view.

| Test file | What it checks |
|---|---|
| `test_api.py` | Sign-in, catalogue, cart and order basics |
| `test_stock.py` | Stock limit, stock board sort, insights, conference gear counts |
| `test_office_rule.py` | Only the People team can send to an office |
| `test_flags.py` | Flag threshold, People team approve and decline, flag and cancel |
| `test_flag_approval_link.py` | Added 20 Dec 2026. Approval links in flag messages: approves once, refuses a second approval, a wrong person, an expired or a tampered link, and a link carries no address |
| `test_cancel_window.py` | Five-minute free cancel, cut-off, role and shipped checks |
| `test_tracking_outbox.py` | Tracking emails once per tracking number; repeats send nothing |
| `test_batch.py` | Office batch from the employees table: consented sizes, totals, stale headcount, sheet import rules. Rewritten 17 Dec 2026 |
| `test_kpi_sort.py` | KPIs and spend by role; stock board order |
| `test_webhook_idempotency.py` | Added 17 Dec 2026. Repeated event IDs change nothing; failed events can be retried |
| `test_ledger.py` | Added 17 Dec 2026. Charges per line, refund on cancel, repeated cancel, month and year spend |
| `test_onboarding.py` | Added 17 Dec 2026. Onboarding webhook (idempotent, consent off and on), home office (and no home office), ship-by, on-site and ship branches, approval, override (no decline), check-off, consent withdrawal, start-date change |
| `test_ship_window.py` | Added 17 Dec 2026 (final round). The window is processing + restock + transit + buffer; the breakdown on the cart, an order, a too-soon rejection and a kit approval |
| `test_shipping_business_days.py` | Added 17 Dec 2026. Business days, public holidays of the origin and destination, order ship-by and the country check |
| `test_sizes_and_roles.py` | Added 17 Dec 2026. Sizes sheet import rules, and what each role can see (member, manager, People team) |

## Endpoints

All under `/api`. Roles: **any** means any signed-in user.

| Method and path | Who | What |
|---|---|---|
| `GET /products` (`?collection=`) | any | Catalogue. No prices. Conference gear is counts only for members. |
| `GET /products/{id}` | any | Variants with "N in stock", lead time and substitute when out. Unit cost for the People team only. |
| `POST /cart` | any | Create a cart from `lines` (`sku`, `quantity`). Stock is not refused here; it shows as a warning. Returns `ship_window`, the window's breakdown. |
| `GET /cart/{id}` | owner | Read a cart, with `ship_window`. |
| `PATCH /cart/{id}` | owner | Replace the cart's lines. Returns `ship_window`. |
| `POST /orders` | any | Place an order. 201 when `placed` or `flagged`, with `ship_window`. 422 with `status: rejected`, `message` and `reason` otherwise; a too-soon date also returns `earliest_date_needed` and `ship_window`. |
| `GET /orders` (`?all=true`) | any; People team with `all` | The caller's orders. |
| `GET /orders/{id}` | owner or People team | One order. |
| `POST /orders/{id}/cancel` | owner or People team | Cancel: free for 5 minutes, then until the cut-off. Writes a reversal for each budget charge. A second cancel returns the order and changes nothing. Outside the window: 409. |
| `POST /help/messages` | any | Help chat: FAQ answer, or escalation to the People team. |
| `GET /gifting/bundles` | any | The three customer gifting bundles. |
| `POST /gifting/requests` | any | Custom gifting request, sent to the People team. |
| `GET /me` | any | Profile and sender defaults for the order form. |
| `GET /admin/kpis` | manager, People team | KPIs from first-principles.md section 7. Spend change for the People team only. |
| `GET /admin/spend?period=month\|year` | People team | Spend by team, read from the budget ledger (charges minus reversals). |
| `GET /admin/stock` | manager, People team | Stock board: out of stock, then low, then in stock, with an insight per SKU. |
| `GET /admin/flags?status=` | People team (all); manager (own team, read-only) | Flagged orders with their context. |
| `POST /admin/flags/{id}/decide` | People team | `{"decision": "approve" \| "decline", "note": "..."}`. Recorded; no Slack message. |
| `GET /flags/{id}/approval?token=` | the person the link was sent to (manager of the ordering team, or People team) | What the approval page shows: event context, no recipient address. Refused when the token is not valid, has expired, or was sent to someone else. Added 20 Dec 2026. |
| `POST /flags/{id}/approve-by-link` | as above | `{"token": "..."}`. Approves once, as the People team's approval does; a second approval is refused with who approved and when. Added 20 Dec 2026. |
| `GET /admin/batch?office=San Francisco` | People team | Office batch from `employees`: counts by item and size (consented only), totals, headcount date, stale flag. Changed 17 Dec 2026; see "Office batch" below. |
| `GET /me/sizes` | any | The signed-in person's own sizes. Nobody else's row can be requested. |
| `POST /webhooks/onboarding` | onboarding secret | Onboarding event (`event_id`, `employee_id`, `name`, `email`, `office`, `home_office`, `start_date`, `sizes`, `consent`). `office` is the HR office; `home_office` is the sign-up's answer, and the kit ships there. Blank `home_office`: no kit is drafted and the People team queue is told. Idempotent on `event_id`. Header `X-Onboarding-Secret`. Consent on drafts a starter kit. |
| `POST /admin/sizes/import` | People team | The sizes sheet as CSV text in the body. Upserts `employees`. STUB: see "Sizes sheet". |
| `GET /admin/employees` | People team | Every employee row, with names and sizes. |
| `GET /admin/orders` | People team | Every order across the store, newest first, read-only. Each row adds `placed_by` (name and email; null for a starter kit from onboarding). Managers are refused. |
| `GET /admin/spend/funding?period=` | People team | Spend split by budget: company-funded (starter kits) and team-funded. The team totals in `GET /admin/spend` are unchanged. |
| `GET /admin/headcount` | manager (own team), People team (all teams) | Headcount and counts by size per team. No names, emails or ids. |
| `GET /admin/onboarding?status=` | People team | Onboarding to-dos, with open tasks and the starter kit. |
| `POST /admin/onboarding/{id}/check-off` | People team | Mark a to-do `appropriately_onboarded` when it has no open kit task and no draft kit. |
| `GET /admin/tasks?status=` | People team | People team tasks: assemble on site, or ship by a date. |
| `POST /admin/tasks/{id}/check-off` | People team | Close a task. A kit task also marks its to-do `appropriately_onboarded`. Refused until its kit is approved. |
| `POST /admin/starter-kits/{id}/approve` | People team | Approve a draft kit: reserve stock, write the ledger charges. Returns `ship_window`. |
| `POST /admin/starter-kits/{id}/override` | People team | Override a draft kit's `office`, `fulfilment` (`on_site` or `ship`) or `ship_by`. Body `{"note": "..."}` is required, plus at least one change. The note and the change are recorded on the order (`overrides`). The kit stays approvable. The People team cannot decline a kit. |
| `POST /webhooks/warehouse` | warehouse (secret) | Tracking (`type: tracking`) or stock (`type: stock`). Header `X-Warehouse-Secret`. An optional `event_id` makes a repeat return 200 `already_processed` with no further effect. |
| `GET /healthz` | anyone | Liveness. Not under `/api`. |

Rejections are 422 with a JSON body. Permission failures are 401 (no or unknown user) or 403 (wrong role). Cancel-window and status conflicts are 409.

### Office batch (changed 17 Dec 2026)

`GET /admin/batch` keeps its response keys, with these changes: `source` is the latest sizes-sheet import (`import_id`, `sha256`, `source_name`, `imported_at`), or `null`; a new `headcount` object gives `employees` and `consented`; `headcount_age_days` is `null` when there are no employees; the no-data message now reads "No employees are recorded for this office yet." Items are T-shirt and Hoodie. Sizes count only for consented employees. The headcount date is the latest `updated_on` for the office, and a date older than 30 days is flagged with the message from first-principles.md section 8.

## Onboarding

**Flow.** The HR system posts an onboarding event to `POST /api/webhooks/onboarding`. Every event stores the employee and an onboarding to-do. Consent decides the rest:

1. **Consent off.** The employee and the to-do are stored. No sizes are stored and no kit is drafted. The to-do is checked off directly (`POST /api/admin/onboarding/{id}/check-off`).
2. **Consent on.** The sizes are stored in `employees`, and a starter kit is drafted: one T-shirt and one Hoodie in their sizes, and one Drink bottle. The draft is `draft_pending_approval`. It is not charged and nothing ships until the People team approves it.
3. **Branch, decided at drafting.** The kit goes to the starter's **home office** from the sign-up, not the HR office. If the home office holds the whole kit (`office_stock`), the kit is assembled on site. The People team gets the task "Assemble onboarding kit on site, office X, by <start date>" and a ping. Otherwise the People team gets "Ship kit by <date>". If the sign-up gives no home office, no kit is drafted: the People team gets a "Confirm home office" task and a queue message, and the kit is drafted when a later event names one.
   The ship-by date is the start date minus the **ship window** in business days: processing (1) + restock lead time + transit (5) + buffer (1). The restock lead time is the warehouse's figure for the kit's slowest item (0 when it is in stock), added to transit, not compared with it. Weekends and public holidays of the origin and the home office's country are skipped. For example, a 21-day restock gives a 28-business-day window. The restock lead time is asked of the warehouse API, not stored in the database. If the API has no lead time for a SKU, the kit cannot be approved until it does, and the People team is told why. The window's breakdown (`processing_days`, `restock_days`, `transit_days`, `buffer_days`, `total_business_days`) is returned on the cart, the order and the kit.
4. **Approve.** `POST /api/admin/starter-kits/{id}/approve` reserves stock and writes the ledger charges. The charges are paid from the company budget (`funding = company`) and attributed to the People team. An item that is out of stock blocks approval, with the reason said. No substitutes are offered in phase one.
5. **Check off.** `POST /api/admin/tasks/{id}/check-off` closes the task and marks the to-do `appropriately_onboarded`.

Every rule and its open questions are in [DECISIONS.md](DECISIONS.md), under "Added 17 Dec 2026 (onboarding)".

## Sizes sheet (STUB)

`data/sizes_sheet.csv` is a sample: 12 invented people, six in San Francisco (dated July 2026, so the batch shows the stale prompt) and six in London (December 2026). The header is `employee_id, name, office, team, role, t_shirt_size, hoodie_size, consent, updated_on`.

**STUB.** The real sheet is an Excel workbook. A real workbook would be connected by an Apps Script or Power Query export that posts its CSV to `POST /api/admin/sizes/import`, the same endpoint this sample uses. The import checks every row first, and one bad row imports nothing. A newer record in the database is never overwritten by an older sheet row.

Import the sample by hand:

```bash
curl -s -X POST -H "X-User-Email: people@example.com" -H "Content-Type: text/csv" \
  --data-binary @data/sizes_sheet.csv http://127.0.0.1:8000/api/admin/sizes/import
```

## Roles for sizes and onboarding

| Role | Sees | Cannot see |
|---|---|---|
| People team | every employee row (names and sizes), the batch, the onboarding list, kit decisions, check-offs, the sheet import | nothing withheld |
| Manager | headcount and counts by size for their own team | names, emails, ids, other teams, the batch |
| Member | their own sizes (`GET /api/me/sizes`) | anyone else's row, any list |

A member's row is found by their email. The sheet has no email column, so a sheet row is linked to a member only once an onboarding event has supplied the email. The seed links `E-1001` to `member@example.com` as a demo.

## Connection to the design

The design (v3, `d_36bf8a4c30df4df85fc9`, artboard 9 "People team: office batch order"; the same panel is v4 screen 12) has a panel for the office batch, with a "Headcount was last confirmed 14 July 2026" banner and an "Open headcount sheet" button. The onboarding events map to it like this: a sizes-sheet row or an onboarding event updates the `employees` table, which fills the batch's counts and moves its headcount date forward. The batch's stale banner reads the same date. The sheet import is what "Open headcount sheet" leads to. Screen 12 has no onboarding panel: the to-do list, the kit approval queue and the tasks are new, and they need a place on that screen or a screen of their own. **TO CONFIRM** with the owner.

## Screen to endpoint map

Design v3 (`d_36bf8a4c30df4df85fc9`) artboards, and what each one calls. The v4 screen numbers (`d_f72bf8c2fe6aea96b4c0`) stay in the first column, because the rules cite them.

| Design (v3 artboard; v4 screen) | Calls |
|---|---|
| Home: 1 (v4 1). Shop tiles; kit cards with "Order again" | `GET /products`; "Order again" adds the kit's lines with `POST /cart` or `PATCH /cart/{id}`, then opens the cart |
| Shop by category: 2 (v4 2, 2b with help chat). Conference | `GET /products?collection=conference`; `POST /help/messages` for the chat |
| Shop by category: 2 (v4 3). Recruiting | `GET /products?collection=recruiting` |
| Shop by category: 2 (v4 4). Marketing | `GET /products?collection=marketing` |
| Shop by category: 2 (v4 5). General | `GET /products?collection=general` |
| Customer gifting: 5 (v4 6). Three bundles, custom request | `GET /gifting/bundles`; `POST /gifting/requests` |
| Shop by category: 2 (v4 7). Accessories | `GET /products?collection=accessories` |
| Checkout: 4 (v4 8.1 to 8.4). The five steps, cart to date | `POST /cart`; `GET /cart/{id}`; `PATCH /cart/{id}`; `GET /me` for the sender defaults; `recipient` in `POST /orders`, where an office address by a non-People-team user returns 422 with the purpose question; `date_needed` in `POST /orders`, and no ship date is chosen |
| Order and help: 6 (v4 8.5 and 9). Order placed, cancel window, Contact, help | `POST /orders` response; `POST /orders/{id}/cancel`; `GET /orders/{id}`; `POST /help/messages` |
| Product page: 3 (v4 10). N in stock, lead time, substitute | `GET /products/{id}`; a 422 with "N in stock" from `POST /orders` |
| People team admin: 7 (v4 12). KPIs, spend, stock, flags, office batch: 9 | `GET /admin/kpis`; `GET /admin/spend`; `GET /admin/stock`; `GET /admin/flags`; `POST /admin/flags/{id}/decide`; `GET /admin/batch` |
| Warehouse (tracking and stock sync), no artboard | `POST /webhooks/warehouse` |

## Code layout

```
app/
  main.py             app factory, router mounting, error handler
  config.py           settings from environment variables and .env
  db.py               engine, session factory, table setup
  models.py           SQLAlchemy tables
  schemas.py          request bodies (Pydantic v2)
  constants.py        roles, order and stock states, sizes
  deps.py             session, settings, signed-in user, role checks (stub sign-in)
  views.py            what each role may see (prices, cost, conference gear)
  errors.py           one error type for the API
  routers/            HTTP routes, one module per area
  services/
    orders.py         carts, placement checks, receipts, cancellation
    ledger.py         budget ledger: charges, reversals, idempotency keys
    webhooks.py       warehouse events, processed once per event ID
    stock.py          stock limit and reservations
    flags.py          flag threshold, People team queue, decisions
    outbox.py         every outgoing message, recorded (stub delivery)
    tracking.py       tracking numbers, tracking emails, warehouse stock updates
    shipping.py       ship-by and cancel cut-off from the date needed
    kpis.py           KPIs, spend, stock board and insights
    batch.py          office batch and team headcount, from employees
    warehouse.py      warehouse interface, stub client, demand sync
    help.py           help chat FAQ and escalation (stub)
    gifting.py        bundles and custom requests
    onboarding.py     onboarding events, home office, starter kit drafts, approval, override, check-offs (added 17 Dec 2026)
  routers/people.py   People team: employees, headcount, sheet import, onboarding, kits, tasks (added 17 Dec 2026)
  services/sizes_sheet.py  sizes sheet import (STUB source: CSV) (added 17 Dec 2026)
data/sizes_sheet.csv  sample sizes sheet (replaces data/sample_sizes.csv) (added 17 Dec 2026)
seed.py               sample data: the six items, offices, users, sizes sheet, office stock, orders
tests/                pytest suite
```

## What is stubbed

Each stub is marked in its code with `STUB`. None of them calls another system.

Added 17 Dec 2026: the sizes sheet (CSV sample, not Excel), office stock (sample quantities), the onboarding sender (the secret header is a stub, and no HR connection exists), and the demo link from a member to their sheet row.

- **Sign-in.** The `X-User-Email` header, looked up in the users table. Not for production.
- **Outgoing messages.** Email, SMS, the People team queue and warehouse pushes are written to the `outbox` table and logged. Nothing is delivered.
- **Warehouse.** `StubWarehouseClient` answers lead times from a table, and records pushed demand. The real API goes behind the `WarehouseClient` interface.
- **Warehouse sync schedule.** No scheduler. Run `python -m app.services.warehouse` by hand.
- **Slack.** Not connected. Flag decisions are recorded without a Slack message, as the brief asks.
- **Help chat.** Keyword FAQ only. Phase two would let it act on the page.
- **Shipping.** Ship-by is calculated and stored. No carrier or pick job. The ship window is processing + restock + transit + buffer, in business days (final round, 17 Dec 2026).
- **Photos.** None. `image_url` is empty.
- **Site analytics.** Sample `site_visits` rows.
- **Office address.** A placeholder in seed data.
- **Payments.** None, by design.
- **Gifting bundle contents.** Empty, "to confirm" on the design.

## Phase two, not in this build

Caps and thresholds beyond the flag, the help chat acting on the page, the People team's confirm-and-send step for office batches, the sizes sheet's Excel and Apps Script side, a real database for sizes, and a Stripe module if it is ever wanted.

## Open questions

Every rule with a "to confirm" marker is listed in [DECISIONS.md](DECISIONS.md). The biggest are the flag rule details, the managers' access level, the office detection method, and the sizes data's retention period. Added 17 Dec 2026: the starter kit's contents, the processing and transit days, who approves a kit when the People team is out, what a start-date change does to an approved kit, and whether managers see names.
