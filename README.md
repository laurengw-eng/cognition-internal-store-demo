# Cognition internal merch store: demo backend

The Python backend for an internal merch store built for Cognition. Staff order merch for events, recruiting and marketing. The People team approves large orders and handles office batches. The goal of the website is self-sufficiency, with less friction and fewer mistakes.

This is a demo, built and iterated on for my portfolio. It shows the thinking behind the merch store: stock limits, the office rule, flags for large orders, the cancel window, tracking, and the People team's view. Stubs stand in for everything that touches another system.

- Rules and their sources: [DECISIONS.md](DECISIONS.md)
- Source of the rules: `docs/first-principles.md` in the people-ops case study (sections 6 to 11)
- Design: Blob design record `d_f72bf8c2fe6aea96b4c0`, "Cognition merch store: desktop design (v4)"

No Stripe checkout is built. Orders go to team budgets, not cards.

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

Open `http://127.0.0.1:8000/docs` for the interactive API. Use `python seed.py --reset` to start over.

### Demo sign-in

Every API call except `/healthz` and the warehouse webhook takes the header `X-User-Email`. The seeded users are:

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
  -d '{"cart_id":1,"recipient":{"name":"A Person","address":"1 Example St, Oakland, CA","city":"Oakland","location_type":"home","contact":"a@example.com"},"date_needed":"2027-01-20"}' \
  http://127.0.0.1:8000/api/orders
```

## Tests

```bash
pytest
```

Each test uses its own in-memory database. 84 tests in all. The suite covers the stock limit, the office rule, the flag threshold, the cancel window, tracking emails through the outbox, batch totals and the stale-date flag, the stock sort and KPI roles, and the API basics. Added 17 Dec 2026: webhook idempotency and the budget ledger with refund on cancel.

| Test file | What it checks |
|---|---|
| `test_api.py` | Sign-in, catalogue, cart and order basics |
| `test_stock.py` | Stock limit, stock board sort, insights, conference gear counts |
| `test_office_rule.py` | Only the People team can send to an office |
| `test_flags.py` | Flag threshold, People team approve and decline, flag and cancel |
| `test_cancel_window.py` | Five-minute free cancel, cut-off, role and shipped checks |
| `test_tracking_outbox.py` | Tracking emails once per tracking number; repeats send nothing |
| `test_batch.py` | Sizes import, office batch totals, stale headcount |
| `test_kpi_sort.py` | KPIs and spend by role; stock board order |
| `test_webhook_idempotency.py` | Added 17 Dec 2026. Repeated event IDs change nothing; failed events can be retried |
| `test_ledger.py` | Added 17 Dec 2026. Charges per line, refund on cancel, repeated cancel, month and year spend |

## Endpoints

All under `/api`. Roles: **any** means any signed-in user.

| Method and path | Who | What |
|---|---|---|
| `GET /products` (`?collection=`) | any | Catalogue. No prices. Conference gear is counts only for members. |
| `GET /products/{id}` | any | Variants with "N in stock", lead time and substitute when out. Unit cost for the People team only. |
| `POST /cart` | any | Create a cart from `lines` (`sku`, `quantity`). Stock is not refused here; it shows as a warning. |
| `GET /cart/{id}` | owner | Read a cart. |
| `PATCH /cart/{id}` | owner | Replace the cart's lines. |
| `POST /orders` | any | Place an order. 201 when `placed` or `flagged`. 422 with `status: rejected`, `message` and `reason` otherwise. |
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
| `GET /admin/batch?office=San Francisco` | People team | Office batch: counts by item and size, totals, headcount date, stale flag. |
| `POST /webhooks/warehouse` | warehouse (secret) | Tracking (`type: tracking`) or stock (`type: stock`). Header `X-Warehouse-Secret`. An optional `event_id` makes a repeat return 200 `already_processed` with no further effect. |
| `GET /healthz` | anyone | Liveness. Not under `/api`. |

Rejections are 422 with a JSON body. Permission failures are 401 (no or unknown user) or 403 (wrong role). Cancel-window and status conflicts are 409.

## Screen to endpoint map

The design (v4) screens, and what each one calls.

| Design screen | Calls |
|---|---|
| 1. Home (shop tiles, "Order again") | `GET /products`; `GET /orders` to reorder, then `POST /cart` with the same lines |
| 2. Conference, and 2b. Conference with help chat | `GET /products?collection=conference`; `POST /help/messages` for the chat |
| 3. Recruiting | `GET /products?collection=recruiting` |
| 4. Marketing | `GET /products?collection=marketing` |
| 5. General | `GET /products?collection=general` |
| 6. Customer gifting (three bundles, custom request) | `GET /gifting/bundles`; `POST /gifting/requests` |
| 7. Accessories | `GET /products?collection=accessories` |
| 8.1 Orders: confirm your cart | `POST /cart`; `GET /cart/{id}`; `PATCH /cart/{id}` |
| 8.2 Orders: your details (pre-filled) | `GET /me` for defaults; `sender` in `POST /orders` |
| 8.3 Orders: recipient (all fields required) | `recipient` in `POST /orders`. An office address by a non-People-team user returns 422 with the purpose question. |
| 8.4 Orders: date you need it by | `date_needed` in `POST /orders`. No ship date is chosen. |
| 8.5 Orders: order placed (cancel window, contact) | `POST /orders` response; `POST /orders/{id}/cancel`; `GET /orders/{id}`; `POST /help/messages` for Contact |
| 9. Help | `POST /help/messages` |
| 10. Product page (N in stock, lead time, substitute) | `GET /products/{id}`; a 422 with "N in stock" from `POST /orders` |
| 12. People team admin (KPIs, spend, stock, flags, office batch) | `GET /admin/kpis`; `GET /admin/spend`; `GET /admin/stock`; `GET /admin/flags`; `POST /admin/flags/{id}/decide`; `GET /admin/batch` |
| Warehouse (tracking and stock sync) | `POST /webhooks/warehouse` |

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
    batch.py          sizes CSV import and the office batch
    warehouse.py      warehouse interface, stub client, demand sync
    help.py           help chat FAQ and escalation (stub)
    gifting.py        bundles and custom requests
seed.py               sample data: the six items, offices, users, sizes, orders
data/sample_sizes.csv invented sample sizes (opaque person refs)
tests/                pytest suite
```

## What is stubbed

Each stub is marked in its code with `STUB`. None of them calls another system.

- **Sign-in.** The `X-User-Email` header, looked up in the users table. Not for production.
- **Outgoing messages.** Email, SMS, the People team queue and warehouse pushes are written to the `outbox` table and logged. Nothing is delivered.
- **Warehouse.** `StubWarehouseClient` answers lead times from a table, and records pushed demand. The real API goes behind the `WarehouseClient` interface.
- **Warehouse sync schedule.** No scheduler. Run `python -m app.services.warehouse` by hand.
- **Slack.** Not connected. Flag decisions are recorded without a Slack message, as the brief asks.
- **Help chat.** Keyword FAQ only. Phase two would let it act on the page.
- **Shipping.** Ship-by is calculated and stored. No carrier or pick job.
- **Photos.** None. `image_url` is empty.
- **Site analytics.** Sample `site_visits` rows.
- **Office address.** A placeholder in seed data.
- **Payments.** None, by design.
- **Gifting bundle contents.** Empty, "to confirm" on the design.

## Phase two, not in this build

Caps and thresholds beyond the flag, the help chat acting on the page, the People team's confirm-and-send step for office batches, the sizes sheet's Excel and Apps Script side, a real database for sizes, and a Stripe module if it is ever wanted.

## Open questions

Every rule with a "to confirm" marker is listed in [DECISIONS.md](DECISIONS.md). The biggest are the flag rule details, the managers' access level, the office detection method, and the sizes data's retention period.
