"""People team numbers: the KPIs, the monthly and yearly spend, and the warehouse stock board.

Definitions come from first-principles.md section 7. Where a definition needed a
choice, it is in DECISIONS.md. Cost data (spend, unit cost) is only returned to the
People team; the caller decides that by passing `include_cost`.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from statistics import mean
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import CHANNEL_PEOPLE_TEAM, FUNDING_COMPANY, FUNDING_TEAM, LIVE_ORDER_STATUSES, ROLE_PEOPLE_TEAM, STOCK_RANK
from app.models import LedgerEntry, Order, OrderLine, OutboxMessage, Product, SiteVisit, Variant
from app.services.stock import stock_state


def _month_start(moment: datetime) -> datetime:
    return moment.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month(moment: datetime) -> datetime:
    return (moment.replace(day=28) + timedelta(days=4)).replace(day=1)


def period_bounds(period: str, as_of: datetime) -> tuple[datetime, datetime]:
    """Calendar month or calendar year containing `as_of`, as [start, end)."""
    if period == "year":
        start = as_of.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, start.replace(year=start.year + 1)
    start = _month_start(as_of)
    return start, _next_month(start)


def spend_by_team(session: Session, start: datetime, end: datetime) -> dict[str, int]:
    """Charges minus reversals per team, from the budget ledger (services/ledger.py), in cents.

    Reversals are stored negative, so the sum is already charges minus reversals. A team whose
    charge was reversed in the same period shows 0.
    """
    rows = session.execute(
        select(LedgerEntry.team, func.sum(LedgerEntry.amount))
        .where(LedgerEntry.created_at >= start, LedgerEntry.created_at < end)
        .group_by(LedgerEntry.team)
    ).all()
    return {team: int(total or 0) for team, total in rows}


def spend_by_funding(session: Session, start: datetime, end: datetime, funding: str) -> int:
    """Charges minus reversals paid from one budget ('team' or 'company'), in cents. Entries from before the funding column count as team."""
    total = session.scalar(
        select(func.sum(LedgerEntry.amount)).where(
            LedgerEntry.created_at >= start,
            LedgerEntry.created_at < end,
            func.coalesce(LedgerEntry.funding, FUNDING_TEAM) == funding,
        )
    )
    return int(total or 0)


def spend_funding_report(session: Session, period: str, as_of: datetime) -> dict[str, Any]:
    """Spend split by the budget it came from: company (starter kits) or team."""
    start, end = period_bounds(period, as_of)
    return {
        "period": period,
        "from": start.date().isoformat(),
        "to_exclusive": end.date().isoformat(),
        "company_funded_cents": spend_by_funding(session, start, end, FUNDING_COMPANY),
        "team_funded_cents": spend_by_funding(session, start, end, FUNDING_TEAM),
    }


def spend_report(session: Session, period: str, as_of: datetime) -> dict[str, Any]:
    """Spend by team. Kits are attributed to the sender's team (People for onboarding kits). See spend_funding_report for the company-budget split."""
    start, end = period_bounds(period, as_of)
    by_team = spend_by_team(session, start, end)
    total = sum(by_team.values())
    teams = [
        {
            "team": team,
            "spend_cents": cents,
            "share_pct": round(100 * cents / total, 1) if total else 0.0,
        }
        for team, cents in sorted(by_team.items(), key=lambda item: -item[1])
    ]
    return {
        "period": period,
        "from": start.date().isoformat(),
        "to_exclusive": end.date().isoformat(),
        "total_cents": total,
        "teams": teams,
    }


def month_over_month_pct(session: Session, now: datetime) -> float | None:
    """This month so far against the same number of days of last month. None when last month was 0.

    Comparing a part month with a whole month would always look like a drop, so the
    previous month is cut to the same number of days. To confirm.
    """
    cur_start = _month_start(now)
    prev_start = _month_start(cur_start - timedelta(days=1))
    elapsed = now - cur_start
    prev_end = min(prev_start + elapsed, cur_start)
    current = sum(spend_by_team(session, cur_start, now + timedelta(seconds=1)).values())
    previous = sum(spend_by_team(session, prev_start, prev_end).values())
    if previous == 0:
        return None
    return round(100 * (current - previous) / previous, 1)


def kpis(session: Session, settings: Settings, now: datetime, viewer_role: str) -> dict[str, Any]:
    include_cost = viewer_role == ROLE_PEOPLE_TEAM
    week_start = now - timedelta(days=7)
    window_start = now - timedelta(days=settings.demand_window_days)

    # Average time on the website per user: mean of each user's average visit, in minutes.
    per_user = session.execute(
        select(SiteVisit.user_id, func.avg(SiteVisit.duration_seconds))
        .where(SiteVisit.started_at >= window_start)
        .group_by(SiteVisit.user_id)
    ).all()
    avg_minutes = round(mean(float(avg) for _, avg in per_user) / 60, 1) if per_user else None

    requests_week = session.scalar(
        select(func.count(OutboxMessage.id)).where(
            OutboxMessage.channel == CHANNEL_PEOPLE_TEAM, OutboxMessage.created_at >= week_start
        )
    ) or 0

    office_week = session.scalar(
        select(func.count(Order.id)).where(
            Order.to_office.is_(True), Order.status.in_(LIVE_ORDER_STATUSES), Order.placed_at >= week_start
        )
    ) or 0
    office_non_people = session.scalar(
        select(func.count(Order.id)).where(
            Order.to_office.is_(True),
            Order.status.in_(LIVE_ORDER_STATUSES),
            Order.placed_at >= week_start,
            Order.placed_by_role != ROLE_PEOPLE_TEAM,
        )
    ) or 0

    completed_week = session.scalar(
        select(func.count(Order.id)).where(Order.status.in_(LIVE_ORDER_STATUSES), Order.placed_at >= week_start)
    ) or 0

    return {
        "average_minutes_on_site_per_user": avg_minutes,
        "weekly_requests_to_people_team": requests_week,
        "month_over_month_spend_increase_pct": month_over_month_pct(session, now) if include_cost else None,
        "orders_to_office_this_week": office_week,
        "orders_to_office_not_by_people_team_this_week": office_non_people,
        "guard_completed_orders_this_week": completed_week,
        "targets": {
            "orders_to_office_not_by_people_team": 0,
            "month_over_month_spend_increase": "no unexplained increase",
        },
    }


def stock_board(session: Session, settings: Settings, now: datetime) -> list[dict[str, Any]]:
    """Every active SKU with its state and one insight, sorted out of stock, then low, then in stock."""
    window_start = now - timedelta(days=settings.demand_window_days)
    lines = session.execute(
        select(OrderLine.variant_id, Order.ref, Order.purpose, OrderLine.quantity)
        .join(Order, Order.id == OrderLine.order_id)
        .where(Order.status.in_(LIVE_ORDER_STATUSES), Order.placed_at >= window_start)
    ).all()
    demand: dict[int, int] = {}
    biggest: dict[int, tuple[int, str | None, str | None]] = {}
    for variant_id, ref, purpose, qty in lines:
        demand[variant_id] = demand.get(variant_id, 0) + qty
        if variant_id not in biggest or qty > biggest[variant_id][0]:
            biggest[variant_id] = (qty, ref, purpose)

    variants = session.scalars(
        select(Variant).join(Product).where(Product.active.is_(True)).order_by(Product.name, Variant.sku)
    ).all()
    rows: list[dict[str, Any]] = []
    for v in variants:
        state = stock_state(v, settings.low_stock_threshold)
        held = demand.get(v.id, 0)
        cover: float | None = None
        if held > 0:
            cover = 0.0 if v.available <= 0 else round(v.available / (held / settings.demand_window_days), 1)
        insight = None
        if state == "out_of_stock":
            insight = {"type": "stock_out", "action": "Draft a reorder for the People team to approve"}
        elif cover is not None and cover < settings.reorder_cover_days:
            insight = {"type": "reorder", "action": "Draft a reorder for the People team to approve"}
        contributor = None
        if v.id in biggest:
            qty, ref, purpose = biggest[v.id]
            contributor = {"order_ref": ref, "purpose": purpose, "quantity": qty}
        rows.append(
            {
                "sku": v.sku,
                "product": v.product.name,
                "colour": v.colour,
                "size": v.size,
                "on_hand": v.on_hand,
                "reserved": v.reserved,
                "available": v.available,
                "status": state,
                "lead_time_days": v.lead_time_days,
                "days_of_cover": cover,
                "insight": insight,
                "largest_recent_order": contributor,
                "warning": (
                    "Warehouse count is below orders already reserved. Check with the vendor."
                    if v.reserved > v.on_hand
                    else None
                ),
                "substitute_sku": v.substitute_sku if state == "out_of_stock" else None,
            }
        )
    rows.sort(key=lambda r: (STOCK_RANK[r["status"]], r["product"], r["sku"]))
    return rows
