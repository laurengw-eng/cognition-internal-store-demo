# Persona findings, 18 Dec 2026

Status: `pass` means the check passes and the screen agrees; `gap` means the documents say the persona can do it and the site cannot (or the reverse); `conflict` means two sources disagree and the owner needs to decide.

## Employee (role `member`)

| Area | Status | Finding |
|---|---|---|
| Admin page, nav, endpoints | pass | Admin is hidden from the nav. The admin page refuses. Every `/admin` endpoint returns 403. |
| Own carts and orders | pass | Another person's cart or order returns 403 or 404. |
| Unit cost | pass | Not returned to members. |
| Own sizes (`/api/me/sizes`) | gap | No screen. Members cannot see their own sizes on the site. |
| Substitute suggestions | conflict | The product page shows "Suggested substitute" on out-of-stock sizes. Your 18 Dec brief said phase two; DECISIONS section 2 says "rule is to confirm". |
| Team budget | conflict | The admin spend view reads the budget ledger. DECISIONS section 11 covers it; your brief said no team budget. This is People-team only, so an employee does not see it. |

## Manager (role `manager`)

| Area | Status | Finding |
|---|---|---|
| KPIs | pass | The spend change is `null` for managers, and the page does not show it. |
| Stock board | pass | No unit cost. |
| Headcount | pass | No names, emails or ids. |
| Flags | gap | The API lets a manager read flags for their own team (read-only). The admin page only loads flags for the People team, so a manager cannot see them. |
| Own-team headcount | gap | `/api/admin/headcount` exists, but no screen calls it. |
| Batch, spend, employees, decisions | pass | 403 for a manager. |

## People team (role `people_team`)

| Area | Status | Finding |
|---|---|---|
| Spend, batch, flags, stock, KPIs | pass | Shown on the admin page. |
| Onboarding to-dos | gap | `GET /api/admin/onboarding` has no screen. DECISIONS says the onboarding panel is not drawn yet. |
| Starter kits: approve and override | gap | Endpoints exist; no screen. |
| Tasks: assemble on site, ship by a date | gap | Endpoints exist; no screen. |
| Sizes sheet import | gap | Endpoint exists; no screen. |
| Employees list | gap | Endpoint exists; no screen. |
| Reconciliation | gap | Endpoints exist; no screen. DECISIONS does not say who decides these; the matrix assumes the People team only (marked TO CONFIRM). |
| Decline a kit | pass | The decline route is gone, as the owner decided. |
| Confirm-and-send for office batches | pass | Not built, as phase two says. |

## Public availability

- **GitHub:** the repo `laurengw-eng/cognition-internal-store-demo` is already public.
- **Vercel:** the front end at `https://cognition-internal-store-demo.vercel.app` answers 200, but it is an older build: its font file returns 500. Every API call fails with `FUNCTION_INVOCATION_FAILED`, so sign-in and every page with data are broken on the public link. This repo has no Vercel config, and no Vercel CLI or login is on this machine, so it cannot be redeployed from here.
