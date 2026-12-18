# First principles: the internal merch store

This starts from what the people who use the site need and what the situation allows. It derives what should be built and in what order, then compares that with the draft case study. Where they differ, the last section says so. Items in [brackets] still need Lauren's confirmation.

## 0. Why this project

**The trigger.** The site was vendor-hosted. Routine work ran through the vendor's configuration, which meant [specific friction, e.g. repeated manual steps for each change, or waits on the vendor for fixes; to confirm]. The vendor's model also gave the company [specific controls it lacked, e.g. who can change what, audit history, or direct access to its own data; to confirm].

**The switch.** The company changed vendors. That was the event that forced the choice: re-platform on the new vendor's terms, or own the site. Owning it was chosen so the company could set its own controls and reach its own data directly. [Date, the vendor on each side, and what the contract ended or began; to confirm.]

**Why this matters for the case study.** The project is justified by the friction and the missing controls, not by the switch alone. A switch with no operational reason is only cost. The case study should show the friction and the controls first, and the switch as the moment the work became possible.

**What is not yet known.** Lauren's document will supply the specifics. The phrase "direct connection to the manufacturer's API" in the transition needs confirming: a People site may not need a manufacturer's data at all.

## 1. The job

People-operations staff and employees need routine work (recruiting, onboarding, employee information, recognition, requests) to happen without manual handoffs, duplicate records or tribal knowledge. The site exists to make the most frequent of those tasks quick and reliable.

## 2. Constraints

- **Confidentiality.** Internal data, names, screenshots and documents cannot be published. Case-study material must be redrawn with placeholders.
- **Partial ownership.** The author owned the site's roadmap and delivery, not the whole project. Claims must stay within that scope.
- **Shared build.** Another Stanford engineering intern helped with the backend architecture and infrastructure. The case study must credit that work and claim only the author's part.
- **No outcome data.** There is no usage data or stakeholder feedback to report. Outcomes are not claimed.
- **Small team and short time.** Build choices have to be cheap to change.
- **A transition.** Lauren's framing is a move from a vendor-hosted site to one the company owns, with a direct connection to a manufacturer's API. Her document will confirm what that means; it is not yet confirmed.

## 3. What follows

1. **Start from frequency, not from features.** Which workflow do people do most often? That workflow gets built and measured first.
2. **Data before screens.** A single, reliable employee record must exist before onboarding forms, requests or reports can avoid duplicates. So the data model comes before the screens that write to it.
3. **Order the transition by data dependency and by adoption.** Move a workflow to the owned site once its data is in place and its most frequent users have been moved, not all at once.
4. **Connect to an external system only where the data requires it.** A direct API is justified when the site needs live data from that system. Otherwise it adds failure modes.
5. **Permissions follow the data.** Who can see or change a record is decided by its owner, not by the screen.
6. **Redraw wireframes from the built screens.** The wireframes should show the screens people actually use, with placeholder content.

## 4. The order that follows

1. Identify the most frequent workflow and the data it needs. [Confirm from Lauren's use cases.]
2. Build the data model and the single employee record. [Confirm.]
3. Build that workflow's screens, then measure its use. [Confirm which.]
4. Move the next workflow only after step 3 is in use. [Confirm the order.]
5. Add a direct external connection only if a workflow needs live data from it. [Confirm whether the manufacturer API is needed at all.]

## 5. Where the draft departs from first principles

| # | First principles say | Draft says | Why it matters | Change? |
| --- | --- | --- | --- | --- |
| 1 | Claim only what can be checked. | "Built in 6 weeks", and owned its roadmap, milestones, risks and success metrics. | The owner has confirmed the 6 weeks. The ownership claim is stated without a period. | **Confirm** that the ownership scope is accurate. |
| 2 | Keep internal material out of public work. | The live portfolio's Cognition copy includes internal operational anecdotes (merchandise shipments, plush returns, headcount). | Confidential detail is already public. | **Yes.** Remove them from the live copy when the rewrite is approved. |
| 3 | Wireframes show what was built. | The canvas "Cognition website wireframes (public site)" draws cognition.com's public pages. It is not the internal site. | Showing it as her process would misrepresent her work. | **Yes.** Replace with redrawn screens of the internal site after the use cases arrive. |
| 4 | Build order is justified by frequency and data. | The draft lists a sequence (discovery, information architecture, wireframes, build, iteration) without that justification. | A sequence alone does not show why it was right. | **Yes.** Rewrite it from section 4 once the use cases are in. |
| 5 | Name the tools accurately, and say who did what. | "Built with Devin, Cognition's AI software engineer." | Accurate, but the owner must confirm the division of work. | **Confirm.** |
| 6 | Show real artefacts, not placeholders. | The roadmap, milestone, risk and metric tables in the repo are templates with brackets. | A template can be mistaken for the real plan. | **Yes.** Replace with the real roadmap, or label it a template in the published text. |
| 7 | Make an external connection only when the data needs it. | The transition to a direct manufacturer API is in the framing. | A People site may not need a manufacturer's API at all, so this may be a conflict between the framing and the job. | **Confirm** what the manufacturer is, and whether the site needs its data. |
| 8 | Claim no outcomes without data. | The draft avoids adoption numbers. | This is correct and should stay that way. | No change. |

## 6. Decisions from the owner (17 Dec 2026)

These are settled inputs to the merch store design. They apply to the v1 wireframes and the canvas.

- **Stock.** Out of stock and an estimated lead time show on the front end and on the People team's back end. SKUs come from the vendor, who holds the stock in a warehouse.
- **Prices.** Hidden on the front end. The People team sees cost and the month's spend on the back end.
- **Event orders.** A person enters the event date, location and headcount. The People team decides when to ship so the order arrives on time, not early.
- **Flags.** A flagged order to the People team carries the event's context: its purpose and size. The People team decides whether it is a real flag. The goal is context-based flags, not a flat cap that flags everything over a number.
- **Access.** Managers of each team have full access, as the People team does. Members see slightly less. All members see the closing items, but not conference gear (for example tablecloths), so counts may be needed without contents.

## 7. Success metrics (approved 17 Dec 2026)

Definitions approved by the owner. Targets are set against the baseline below.

| Metric | Definition | How it is measured | Target |
| --- | --- | --- | --- |
| Average time on website per user | Average time a person spends on the store per visit, averaged across users | Existing page-time analytics | Falls from baseline |
| Confusion and troubleshooting | Weekly requests to the People team (Slack messages, questions); repeat requests on the same order count separately | Slack history and a request log | Falls from baseline |
| Month-over-month increase in spend | Change in total merch spend from one month to the next, with any increase explained | Order records and the cost view | No unexplained increase |
| Orders to the office | Orders delivered to an office, counted weekly. Only People team orders should reach an office. | Order records | Zero, except People team orders |
| Guard: completed orders | Completed orders per week | Order records | Does not fall while the others improve |

### Baseline (assumed, to be replaced by measured data)

No measured baseline exists yet. The figures below are assumptions about a fast-growing startup, labelled ASSUMED, and the first quarter of live data replaces them.

- Time on the website per order: ASSUMED 10 to 15 minutes.
- Requests to the People team per 100 orders: ASSUMED 20 to 30.
- Incorrect orders per 100: ASSUMED 5.
- Irresponsible spend: ASSUMED 10% of spend.
- Completed orders per week: ASSUMED unknown; measured in the first month.

One fact is known and is recorded as evidence, not an assumption: 300 plush toys were ordered to the office for a conference, and they stayed there for months. It is an incorrect order (wrong destination and quantity), it is irresponsible spend (no event context, no flag that stopped it), and it shows why event date and location are required.

## 8. Office batch ordering and sizes (owner's input, 17 Dec 2026)

**The job.** When the People team orders merch for an office, the order should be right the first time: the right count of each item in each size, for the headcount that exists now, sent to the vendor without retyping.

**What exists.** An Excel sheet holds each employee's size for each kind of merch they have asked for (T-shirt, hoodie and so on). The size data comes from onboarding, which should write each new starter's sizes into that sheet automatically.

**What we derive.**
- The sizes are the source for pre-filling an office batch, not a separate list that someone maintains by hand. Onboarding writes to it, and the batch order reads from it.
- An office batch starts from a chosen office (for example San Francisco). The system pre-fills the count of each item in each size from that office's people.
- Headcount changes. Every pre-filled count carries the date its headcount was last confirmed. If that date is old, the system shows it and says that starters since then may be missing, and it points to the rows to check. Example text: "These numbers are based on July. Since then, people have probably joined. Check the database for anyone missing."
- Sending: once the People team has checked the counts, the order goes to the vendor, which owns the SKU list, pricing and stock. Stock sync runs automatically every few minutes.

**How it is built (phase one).** An Excel sheet with an Apps Script, reading the sheet and writing the batch order. Onboarding writes new sizes into the sheet. Phase two can move the sheet into a proper database once the process is proven.

**Conflicts with first principles, to resolve.**
- *Personal data.* Each row is a person's body measurements. It needs access limits (People team only), a retention rule, and a note in onboarding that sizes are collected and used for merch. Sizes must not be visible to managers or other staff unless the owner decides so.
- *A stale sheet.* A pre-fill from an old headcount is only as good as its date. The date and the staleness prompt are part of the design, not optional.
- *Automatic send.* Sending to the vendor without a human check removes the one safeguard against a wrong batch. First principles say the People team confirms each batch before it is sent, at least in phase one.
- *Excel as the source.* Excel is fast to start, but two people editing at once, or a broken script, can corrupt counts silently. Each batch should record the sheet version it was built from.

**Size range.** Most apparel comes in XS, S, M, L, XL and XXL. Hats are one size.

**Product photos.** The design's product pictures are a separate decision. Photos from the web are rights-restricted, so the default is photos the company takes or owns of its own merch, cut out on a plain background. A web photo is used only with a rights check and the owner's decision.

## 9. Warehouse sync and insights (owner's input, 17 Dec 2026)

**The job.** The warehouse should see the same order demand the People team sees, and the People team should be told what to act on before a stock-out or an overstock happens.

**What we derive.**
- Demand flows one way, from merch orders and the office batch into the warehouse's view, by SKU, office and team, synced automatically every few minutes.
- The vendor still owns the SKU list, pricing and stock. Our demand data is a forecast for the vendor, not a replacement for their stock count. Where the two disagree, the vendor's count is the truth for availability, and the disagreement is itself flagged.
- Insights are triggered by thresholds, such as stock under about 40 days of demand, out of stock, or a rising trend in a SKU. Each insight names one action.
- Draft orders created from an insight go to the People team for approval before they reach the vendor. Nothing is sent automatically from an insight.

**Conflicts to resolve.**
- *Two sources of stock truth.* The vendor's stock count and our demand data can drift apart. The design shows the vendor's count as availability, but who reconciles them, and how often, is not yet decided.
- *Alert fatigue.* Every threshold produces a message. Insights need a limit per SKU per week, or the People team will stop reading them.
- *Who receives the warehouse view.* The warehouse sees demand. It should not see individual people's sizes or the cost data, which stay with the People team (see section 8).
- *Automatic demand signals.* A trend built from one large event can look like a permanent rise. Insights should show the event they came from, as the otter insight does.

## 10. Checkout, receipts and tracking (owner's input, 17 Dec 2026)

**Order flow (five steps, in order).**
1. **Confirm your cart.** Each line shows its photo, name, colour, size and quantity. No prices are shown.
2. **Your details.** The sender's name, email, team and office are pre-filled from the profile. The sender can edit them.
3. **Recipient.** Recipient name, delivery address, city, location type and contact (phone or email) are all mandatory.
4. **Date you need it by.** A calendar pop-up. The message reads: "Hey, we will figure out when you should send this. Do not worry about it." The orderer never chooses a ship date.
5. **Order placed.** Both the sender and the recipient get a receipt listing the items. Tracking information follows. The cancel button and the cancel window are shown here.

**Removed.** The "large orders are flagged for People team review" message on the basket is removed. People do not need to see flags on their own orders.

**Tracking emails.** When the warehouse or vendor sends tracking, the system emails both the recipient and the sender automatically.

**Stock wording.** The product page says "N in stock". If the quantity is above stock, a short message flashes "N in stock" in place of the quantity error.

**Colours.** The hoodie comes in black and grey. T-shirts come in black and white. Hats come in denim, black and light denim. Colour is chosen above the quantity control.

**Warehouse stock order.** Out of stock comes first, then low stock, then in stock.

**Message the team's manager (18 Dec 2026, owner's 7A).** A flagged order's card has a "Message <team> manager" button. It opens a Slack message to the manager of the team that ordered, with the message pre-written in the text box. It does not send until the person confirms the recipient and the wording. The People team does not contact the orderer. It replaces the earlier "Slack orderer" button.

**Spend toggle.** Spend can be shown per month or per year.

**Batch totals.** The office batch shows the itemised counts by size, plus a total row.

**Chief of Staff bot.** Help uses the actual Devin Bot artwork (the pink gear), not a drawn approximation. Flags use the yellow Devin Bot.

**Background.** Pages use the grey from the Devin Bots screenshots (#f2f2f2). Bubbles and boxes are white.

**Permanent sidebar.** The left menu stays fixed on every screen. The Help chat opens beside the page and pushes it right. Phase one gives help only. Phase two lets the chat act on the page.

## 11. Changes since the first version (17 Dec 2026)

The first version of this document described a People operations site. It has since changed in these ways.

- **Name and scope.** The project is an internal merch store (not a People site), built for staff and for customers, with the People team as the admin.
- **Stock and lead times.** Out of stock and estimated lead time show on the front end and the back end. Out-of-stock items stay visible, greyed, with a suggested substitute. The warehouse API supplies lead times.
- **Prices.** Hidden on the front end. The People team sees cost and monthly spend (and yearly, by toggle) on the back end.
- **Ordering rules (phase one).** Anything in stock can be ordered. Quantities above what the warehouse holds cannot be ordered, and the product page shows "N in stock". Flagged orders go through like any other order: no approval step. The flag is recorded on the backend and the People team reviews it afterwards, and may Slack the orderer. Phase two considered holding flagged orders until the People team approves them; it was judged less important than autonomy and trust in phase one. Caps and thresholds move to phase two.
- **Office restriction.** Only the People team can order to an office. Anyone else who enters an office address sees a warning and a purpose question, with help available.
- **Order flow.** Five steps: confirm cart, sender details (pre-filled), recipient (mandatory fields), date needed (calendar), and order placed. Receipts go to sender and recipient. Tracking emails go out automatically when the warehouse sends tracking.
- **Shipping.** The orderer never chooses a ship date. The system schedules shipping from the delivery address and the date needed by.
- **Cancel and corrections.** Free cancellation for five minutes, then up to a set date. Contact opens a help chat; anything it cannot solve goes to the People team, by office visit or email.
- **Sizes and colours.** Most apparel is XS to XXL; hats are one size. Hoodies come in black and grey, T-shirts in black and white, and hats in denim, black and light denim. Colour is chosen above quantity.
- **Size data.** Sizes live in a sheet filled from onboarding. Office batch orders pre-fill from it, flag stale headcount dates, and show itemised and total counts.
- **Warehouse sync.** Order demand flows to the warehouse every few minutes. Insights flag reorders and stock-outs. Draft orders need People team approval.
- **KPIs.** Average time on website per user; weekly requests to the People team; month-over-month spend increase; orders to the office (zero except People team orders).
- **Slack and bots.** The "Message <team> manager" action opens a Slack message to the ordering team's manager with text pre-written; nothing sends until the person confirms (18 Dec 2026: the manager, not the orderer). Flags use the yellow Devin Bot; help uses the Chief of Staff bot. Both are Devin's own artwork.
- **Navigation.** A permanent left sidebar with a help chat. The basket is a black pill at the top right, "Basket (n)", the same as on Home (18 Dec 2026). The chat opens beside the page; in phase one it gives help only.
- **Visual system.** Cognition's site fonts (nbInternational, stkBureauSerif, GeistMono) and symbol from the brand kit. Page background is light grey (#f2f2f2) as in the Devin Bots screenshots. Bubbles and boxes are white. Blue is used only for the active tab.
- **Prototype behaviour.** Interactive elements that connect to other systems (Slack, spend toggle, calendar) show a popup stating what the connected version would do.
- **Cart reminder (phase one, owner's 8A, 18 Dec 2026).** A cart that is not checked out gets a Slack reminder before 5:00 PM local time, with two choices: "Don't remind me again" and "Yes, checkout". The demo sends nothing. Its cart page shows a banner, "Demo: reminder sent by Slack in the live version", so the reader knows the reminder is the live version's.
- **Order again (18 Dec 2026, owner's 6A).** A kit card on Home adds that kit's items to the one basket and opens it. It does not show "not connected".

## 12. Gaps against standard product practice

These are places where a standard product process would do something differently. They are general practice, not drawn from one book. Each gap is a decision or piece of evidence still missing.

1. **The problem is not yet measured.** Every baseline in section 7 is an assumption. Before any target is trusted, measure the first month, then set targets from the measured baseline.
2. **Customer and user are not separated.** The People team approves and reviews, staff order, and customers receive gifts. Each has different needs and different success measures. Name the primary user first, then list the others as stakeholders.
3. **No assumptions list with tests.** The plan rests on claims such as "people will order responsibly if they feel trusted". Write each as an assumption, say how it would be tested, and say what result would change the plan.
4. **The MVP cut line is implicit.** Phase two items (caps, approval gates, budget balances, Slack actions) are named, but there is no explicit list of what phase one will not do, and why.
5. **No build-versus-buy analysis.** The sizes sheet, Slack, the warehouse system and the budget ledger are each built, stubbed or assumed. Record for each whether it is built, bought, or integrated, and why.
6. **No risk register.** Missing: the warehouse API being unavailable, the vendor's stock count disagreeing with ours, personal sizing data being exposed, and a flag threshold that is wrong for an office.
7. **No rollout plan.** A pilot office first, a rollback path, and a clear date for switching off the old ordering method are all missing.
8. **Discovery evidence is thin.** The conversation drew on analytics and Slack history, but there is no recorded count of people interviewed, no quotes, and no list of problems ranked by how many people raised them.
9. **Decision rights are only partly named.** Who sets the flag threshold, who approves a draft kit when the People team is away, and who owns the sizes sheet need a named owner each.
10. **Time frames are missing.** Targets have no dates, and phase two has no start condition.
